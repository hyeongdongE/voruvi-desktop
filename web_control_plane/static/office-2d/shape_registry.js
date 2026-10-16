(function(root,factory){"use strict";const api=factory();if(typeof module!=="undefined"&&module.exports)module.exports=api;root.AIOffice2DShapes=api})(typeof globalThis!=="undefined"?globalThis:this,function(){"use strict";
const ROOM=Object.freeze({floor:"#e9dfc9",floorLine:"rgba(132,116,87,.09)",wallTop:"#90959d",wallFront:"#747983",wallInner:"#d7d3ca",window:"#b8d6dd",windowLight:"rgba(246,214,145,.28)",deskTop:"#b87948",deskFront:"#8e5534",deskLeg:"#5b4840",monitor:"#31404d",monitorGlow:"#9dbcc0",chair:"#4d5265",chairLight:"#656b80",plant:"#6a8b62",cabinet:"#7b6153",sign:"#384844"});
const AVATARS=Object.freeze({
 avatar_product_01:Object.freeze({skin:"#d8a27d",hair:"#322b2a",hair_style:"bun",shirt:"#d18a54",pants:"#55515a",shoe:"#453a38",accent:"#f1d3a7"}),
 avatar_analysis_01:Object.freeze({skin:"#c88f6d",hair:"#1f252a",hair_style:"crop",shirt:"#667f9e",pants:"#3f4651",shoe:"#302f35",accent:"#d5e0eb",glasses:true}),
 avatar_ui_01:Object.freeze({skin:"#e0ae89",hair:"#51352f",hair_style:"long",shirt:"#a8739b",pants:"#51475d",shoe:"#4a3a48",accent:"#ead8e6"}),
 avatar_ux_01:Object.freeze({skin:"#d19b77",hair:"#2f2929",hair_style:"side",shirt:"#759b91",pants:"#46545a",shoe:"#35383a",accent:"#d9e8e3",glasses:true}),
 avatar_backend_01:Object.freeze({skin:"#d8aa86",hair:"#293039",hair_style:"short",shirt:"#6f9a8a",pants:"#323a43",shoe:"#453b37",accent:"#d7e0d6"}),
 avatar_database_01:Object.freeze({skin:"#c99673",hair:"#23272c",hair_style:"crop",shirt:"#46688a",pants:"#525660",shoe:"#343337",accent:"#d7e1eb"}),
 avatar_frontend_01:Object.freeze({skin:"#e1b18d",hair:"#6f453d",hair_style:"side",shirt:"#b76355",pants:"#355d61",shoe:"#9b7259",accent:"#f1dfc7"}),
 avatar_performance_01:Object.freeze({skin:"#b97f60",hair:"#202126",hair_style:"short",shirt:"#75679c",pants:"#343745",shoe:"#282a30",accent:"#ded7ef",glasses:true}),
 avatar_architecture_01:Object.freeze({skin:"#d7a381",hair:"#4b4542",hair_style:"waves",shirt:"#596f7c",pants:"#39454b",shoe:"#303538",accent:"#d7e1e5"}),
 avatar_review_01:Object.freeze({skin:"#e2b18c",hair:"#382c2c",hair_style:"bob",shirt:"#9b6b62",pants:"#4b4247",shoe:"#3d3438",accent:"#ead7d2",glasses:true}),
 avatar_security_01:Object.freeze({skin:"#9f674f",hair:"#191b1e",hair_style:"long",shirt:"#4d626e",pants:"#2d343b",shoe:"#25282b",accent:"#cbd9df"}),
 avatar_adversary_01:Object.freeze({skin:"#d19a72",hair:"#5b3029",hair_style:"waves",shirt:"#9a5c5c",pants:"#4b3d43",shoe:"#382f33",accent:"#ecd0cf"}),
 avatar_test_01:Object.freeze({skin:"#e4b890",hair:"#28232d",hair_style:"bun",shirt:"#638c7b",pants:"#3d4e4b",shoe:"#313a38",accent:"#d7e9e1"}),
 avatar_release_01:Object.freeze({skin:"#b87d5e",hair:"#292522",hair_style:"short",shirt:"#a07b4f",pants:"#4e463d",shoe:"#39332e",accent:"#ead9bd"}),
 avatar_docs_01:Object.freeze({skin:"#d9a783",hair:"#615046",hair_style:"bob",shirt:"#7d718f",pants:"#4b4654",shoe:"#393641",accent:"#e3dceb"}),
 generic_company_employee:Object.freeze({skin:"#d7a986",hair:"#343434",hair_style:"short",shirt:"#758779",pants:"#4b5358",shoe:"#403c39",accent:"#e3e0d8"})
});
const TASKS=Object.freeze({READY:"#d7b77b",RUNNING:"#6789a0",VERIFYING:"#5f9d93",REVIEWING:"#c38a4d",BLOCKED:"#b45f52",FAILED:"#b45f52",HUMAN_APPROVAL:"#84647c"});
function avatar(key){return AVATARS[key]||AVATARS.generic_company_employee}
function task(state){return TASKS[state]||TASKS.RUNNING}
return{ROOM,AVATARS,TASKS,avatar,task};
});
