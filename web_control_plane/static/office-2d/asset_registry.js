(function(root,factory){"use strict";const api=factory();if(typeof module!=="undefined"&&module.exports)module.exports=api;root.AIOffice2DAssets=api})(typeof globalThis!=="undefined"?globalThis:this,function(){"use strict";
const SOURCES=Object.freeze({});
const shape=kind=>Object.freeze({kind});
const ASSETS=Object.freeze({
 "environment.engineering.shell":shape("environment"),
 "furniture.workstation":shape("furniture"),"furniture.chair":shape("furniture"),
 "prop.plant":shape("prop"),"prop.cabinet":shape("prop"),
 "prop.tech_board":shape("prop"),"prop.test_bench":shape("prop"),
 "furniture.partition":shape("furniture"),"prop.desk_lamp":shape("prop"),
 "avatar.rowan.seated_idle":shape("avatar"),"avatar.rowan.stand_up":shape("avatar"),
 "avatar.rowan.walk_a":shape("avatar"),"avatar.rowan.walk_b":shape("avatar"),
 "avatar.rowan.sit_down":shape("avatar"),"avatar.rowan.seated_work":shape("avatar"),
 "avatar.dae.seated_idle":shape("avatar"),"avatar.dae.seated_work":shape("avatar"),
 "avatar.iris.seated_idle":shape("avatar"),"avatar.iris.seated_work":shape("avatar"),
 "task.ready":shape("task"),"task.running":shape("task"),"task.verifying":shape("task"),
 "task.reviewing":shape("task"),"task.blocked":shape("task"),"task.approval":shape("task")
});
const AVATARS=Object.freeze({
 avatar_backend_01:Object.freeze({identity:"rowan",animations:Object.freeze({SEATED_IDLE:"avatar.rowan.seated_idle",STAND_UP:"avatar.rowan.stand_up",STANDING_IDLE:"avatar.rowan.stand_up",WALK_A:"avatar.rowan.walk_a",WALK_B:"avatar.rowan.walk_b",SIT_DOWN:"avatar.rowan.sit_down",SEATED_WORK:"avatar.rowan.seated_work"})}),
 avatar_database_01:Object.freeze({identity:"dae",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_frontend_01:Object.freeze({identity:"iris",animations:Object.freeze({SEATED_IDLE:"avatar.iris.seated_idle",SEATED_WORK:"avatar.iris.seated_work"})}),
 avatar_product_01:Object.freeze({identity:"hana",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_analysis_01:Object.freeze({identity:"sora",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_ui_01:Object.freeze({identity:"ava",animations:Object.freeze({SEATED_IDLE:"avatar.iris.seated_idle",SEATED_WORK:"avatar.iris.seated_work"})}),
 avatar_ux_01:Object.freeze({identity:"eli",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_performance_01:Object.freeze({identity:"theo",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_architecture_01:Object.freeze({identity:"leon",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_review_01:Object.freeze({identity:"mina",animations:Object.freeze({SEATED_IDLE:"avatar.iris.seated_idle",SEATED_WORK:"avatar.iris.seated_work"})}),
 avatar_security_01:Object.freeze({identity:"nia",animations:Object.freeze({SEATED_IDLE:"avatar.iris.seated_idle",SEATED_WORK:"avatar.iris.seated_work"})}),
 avatar_adversary_01:Object.freeze({identity:"kai",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_test_01:Object.freeze({identity:"maya",animations:Object.freeze({SEATED_IDLE:"avatar.iris.seated_idle",SEATED_WORK:"avatar.iris.seated_work"})}),
 avatar_release_01:Object.freeze({identity:"omar",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})}),
 avatar_docs_01:Object.freeze({identity:"june",animations:Object.freeze({SEATED_IDLE:"avatar.iris.seated_idle",SEATED_WORK:"avatar.iris.seated_work"})}),
 generic_company_employee:Object.freeze({identity:"generic",animations:Object.freeze({SEATED_IDLE:"avatar.dae.seated_idle",SEATED_WORK:"avatar.dae.seated_work"})})
});
function validateRegistry(registry=ASSETS){for(const [id,a] of Object.entries(registry))if(!a||!["environment","furniture","prop","avatar","task"].includes(a.kind))throw Error(`2D shape 자산이 잘못되었습니다: ${id}`);return true}
function resolveAsset(id,registry=ASSETS){const asset=registry[id];if(!asset)throw Error(`자산 레지스트리에 없는 asset_id: ${id}`);return asset}
function resolveAvatar(avatarKey,avatars=AVATARS){return avatars[avatarKey]||avatars.generic_company_employee}
return{SOURCES,ASSETS,AVATARS,validateRegistry,resolveAsset,resolveAvatar};
});
