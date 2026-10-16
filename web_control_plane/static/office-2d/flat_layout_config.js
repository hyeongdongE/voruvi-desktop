(function(root,factory){"use strict";const req=typeof module!=="undefined"&&module.exports;const api=factory(req?require("./layout_config.js"):root.AIOffice2DLayout);if(req)module.exports=api;root.AIOfficeFlatLayout=api})(typeof globalThis!=="undefined"?globalThis:this,function(Base){"use strict";
const point=(x,y,scale=1)=>Object.freeze({x,y,scale});
const polygon=(x,y,w,h)=>Object.freeze([[x,y],[x+w,y],[x+w,y+h],[x,y+h]].map(Object.freeze));
const room=(id,labelKey,x,y,w,h,fill)=>Object.freeze({id,label_key:labelKey,x,y,w,h,fill,polygon:polygon(x,y,w,h),label:Object.freeze([x+14,y+24])});
const DEPARTMENTS=Object.freeze({
 "product-analysis":Object.freeze({department_id:"product-analysis",display_name_key:"department.product_analysis",scene_zone_id:"PRODUCT_ANALYSIS",signage_key:"department.product_analysis",workstation_ids:Object.freeze(["product_01","product_02"]),entry_waypoint:"product_entry",visual_theme_key:"product"}),
 design:Object.freeze({department_id:"design",display_name_key:"department.design",scene_zone_id:"DESIGN",signage_key:"department.design",workstation_ids:Object.freeze(["design_01","design_02"]),entry_waypoint:"design_entry",visual_theme_key:"design"}),
 engineering:Object.freeze({department_id:"engineering",display_name_key:"department.engineering",scene_zone_id:"ENGINEERING_FLOOR",signage_key:"department.engineering",workstation_ids:Object.freeze(["eng_01","eng_02","eng_03","eng_04","eng_05"]),entry_waypoint:"engineering_entry",visual_theme_key:"engineering"}),
 "quality-security":Object.freeze({department_id:"quality-security",display_name_key:"department.quality_security",scene_zone_id:"QUALITY_SECURITY",signage_key:"department.quality_security",workstation_ids:Object.freeze(["quality_01","quality_02","quality_03","quality_04"]),entry_waypoint:"quality_entry",visual_theme_key:"quality"}),
 "operations-documentation":Object.freeze({department_id:"operations-documentation",display_name_key:"department.operations_documentation",scene_zone_id:"OPERATIONS_DOCUMENTATION",signage_key:"department.operations_documentation",workstation_ids:Object.freeze(["ops_01","ops_02"]),entry_waypoint:"ops_entry",visual_theme_key:"operations"})
});
const EMPLOYEES=Object.freeze({
 emp_product_planner:Object.freeze({department_id:"product-analysis",workstation_id:"product_01",phase:.6}),
 emp_repo_analyst:Object.freeze({department_id:"product-analysis",workstation_id:"product_02",phase:2.1}),
 emp_ui_designer:Object.freeze({department_id:"design",workstation_id:"design_01",phase:1.2}),
 emp_ux_designer:Object.freeze({department_id:"design",workstation_id:"design_02",phase:3.7}),
 emp_backend_implementer:Object.freeze({department_id:"engineering",workstation_id:"eng_01",phase:.2}),
 emp_database_implementer:Object.freeze({department_id:"engineering",workstation_id:"eng_02",phase:2.4}),
 emp_frontend_implementer:Object.freeze({department_id:"engineering",workstation_id:"eng_03",phase:4.1}),
 emp_performance_engineer:Object.freeze({department_id:"engineering",workstation_id:"eng_04",phase:1.8}),
 emp_solution_architect:Object.freeze({department_id:"engineering",workstation_id:"eng_05",phase:3.2}),
 emp_code_reviewer:Object.freeze({department_id:"quality-security",workstation_id:"quality_01",phase:.9}),
 emp_security_reviewer:Object.freeze({department_id:"quality-security",workstation_id:"quality_02",phase:2.8}),
 emp_test_adversary:Object.freeze({department_id:"quality-security",workstation_id:"quality_03",phase:4.6}),
 emp_test_engineer:Object.freeze({department_id:"quality-security",workstation_id:"quality_04",phase:1.5}),
 emp_release_engineer:Object.freeze({department_id:"operations-documentation",workstation_id:"ops_01",phase:3.9}),
 emp_technical_writer:Object.freeze({department_id:"operations-documentation",workstation_id:"ops_02",phase:2.6})
});
function workstationSpecs(variant){
 if(variant==="mobile")return[
  ["product_01","product-analysis",105,315],["product_02","product-analysis",255,315],["design_01","design",445,315],["design_02","design",595,315],
  ["eng_01","engineering",90,550],["eng_02","engineering",220,550],["eng_03","engineering",350,550],["eng_04","engineering",480,550],["eng_05","engineering",610,550],
  ["quality_01","quality-security",75,790],["quality_02","quality-security",175,790],["quality_03","quality-security",275,790],["quality_04","quality-security",375,790],
  ["ops_01","operations-documentation",525,790],["ops_02","operations-documentation",625,790]
 ];
 return[
  ["product_01","product-analysis",95,340],["product_02","product-analysis",215,340],["design_01","design",360,340],["design_02","design",480,340],
  ["eng_01","engineering",625,340],["eng_02","engineering",755,340],["eng_03","engineering",885,340],["eng_04","engineering",1015,340],["eng_05","engineering",1120,340],
  ["quality_01","quality-security",90,575],["quality_02","quality-security",195,575],["quality_03","quality-security",300,575],["quality_04","quality-security",405,575],
  ["ops_01","operations-documentation",555,575],["ops_02","operations-documentation",690,575]
 ];
}
function makeLayout(variant){
 const mobile=variant==="mobile",scene=mobile?{width:700,height:1160}:{width:1200,height:860};
 const departmentRegions=mobile?[
  room("product-analysis","department.product_analysis",20,150,320,210,"#fbf8ee"),room("design","department.design",360,150,320,210,"#f8f1f5"),room("engineering","department.engineering",20,385,660,220,"#eef7f3"),room("quality-security","department.quality_security",20,630,430,220,"#eef5f8"),room("operations-documentation","department.operations_documentation",470,630,210,220,"#faf4e9")
 ]:[
  room("product-analysis","department.product_analysis",20,155,250,220,"#fbf8ee"),room("design","department.design",285,155,250,220,"#f8f1f5"),room("engineering","department.engineering",550,155,630,220,"#eef7f3"),room("quality-security","department.quality_security",20,395,450,220,"#eef5f8"),room("operations-documentation","department.operations_documentation",485,395,300,220,"#faf4e9")
 ];
 const operationalZones=mobile?[
  room("VERIFYING","status.verifying",20,875,205,180,"#eef8f5"),room("REVIEWING","status.reviewing",245,875,205,180,"#fff4e8"),room("HUMAN_APPROVAL","status.approval",470,875,210,82,"#f6eff7"),room("BLOCKED","status.blocked",470,973,210,82,"#fff0ee"),room("READY","status.ready",20,1070,660,70,"#fff9e8")
 ]:[
  room("VERIFYING","status.verifying",805,395,175,220,"#eef8f5"),room("REVIEWING","status.reviewing",995,395,185,220,"#fff4e8"),room("HUMAN_APPROVAL","status.approval",20,640,365,145,"#f6eff7"),room("BLOCKED","status.blocked",400,640,385,145,"#fff0ee"),room("READY","status.ready",805,640,375,145,"#fff9e8")
 ];
 const anchors={office_entry:point(mobile?350:600,mobile?1090:815),corridor_west:point(mobile?130:250,mobile?617:385),corridor_center:point(mobile?350:600,mobile?617:385),corridor_east:point(mobile?570:940,mobile?617:385),product_entry:point(mobile?170:145,mobile?365:385),design_entry:point(mobile?520:410,mobile?365:385),engineering_entry:point(mobile?350:865,mobile?585:355),eng_entry:point(mobile?350:865,mobile?585:355),quality_entry:point(mobile?235:245,mobile?855:625),ops_entry:point(mobile?575:635,mobile?855:625)};
 Object.assign(anchors,mobile?{
  task_lane_ready:point(460,1062),task_lane_lower:point(460,862),task_lane_engineering:point(460,617),task_lane_test:point(122.5,862),task_lane_review:point(347.5,862),task_lane_recovery:point(575,862)
 }:{
  task_lane_ready:point(795,712.5),task_lane_lower:point(795,630),task_lane_engineering:point(795,385),task_lane_test:point(892.5,385),task_lane_review:point(1087.5,385),task_lane_recovery:point(592.5,630)
 });
 const specs=workstationSpecs(variant),workstations={},environment=[];
 for(const[id,departmentId,x,y]of specs){const desk=`${id}_desk`,seat=`${id}_seat`,chair=`${id}_chair`,work=`${id}_work`,task=`${id}_task`,entry=DEPARTMENTS[departmentId].entry_waypoint;anchors[desk]=point(x,y-45);anchors[seat]=point(x,y);anchors[chair]=point(x,y+2);anchors[work]=point(x,y);anchors[task]=point(x+34,y-24);workstations[id]=Object.freeze({id,department_id:departmentId,seat_anchor:seat,work_anchor:work,chair_anchor:chair,desk_anchor:desk,task_anchor:task,entry_waypoint:entry,facing:"FRONT",chair_asset_id:"furniture.chair",desk_asset_id:"furniture.workstation"});environment.push(Object.freeze({id:`desk-${id}`,kind:"flat_desk",asset_id:"furniture.workstation",anchor:desk,layer:"FURNITURE_BACK",depth:y-45,workstation_id:id}));environment.push(Object.freeze({id:`chair-${id}`,kind:"flat_chair",asset_id:"furniture.chair",anchor:chair,layer:"FURNITURE_BACK",depth:y,workstation_id:id,occlusion:true}))}
 const zoneCenters=Object.fromEntries(operationalZones.map(value=>[value.id,point(value.x+value.w/2,value.y+value.h/2)]));
 anchors.task_queue=zoneCenters.READY||point(mobile?350:990,mobile?1100:710);anchors.test_portal=zoneCenters.VERIFYING;anchors.review_portal=zoneCenters.REVIEWING;anchors.approval_portal=zoneCenters.HUMAN_APPROVAL;anchors.recovery_portal=zoneCenters.BLOCKED;
 const zones=Object.freeze({READY:Object.freeze({anchor:"task_queue",label_key:"status.ready",task_asset_id:"task.ready"}),RUNNING:Object.freeze({anchor:"engineering_entry",label_key:"status.running",task_asset_id:"task.running"}),VERIFYING:Object.freeze({anchor:"test_portal",label_key:"status.verifying",task_asset_id:"task.verifying"}),REVIEWING:Object.freeze({anchor:"review_portal",label_key:"status.reviewing",task_asset_id:"task.reviewing"}),BLOCKED:Object.freeze({anchor:"recovery_portal",label_key:"status.blocked",task_asset_id:"task.blocked"}),FAILED:Object.freeze({anchor:"recovery_portal",label_key:"status.blocked",task_asset_id:"task.blocked"}),HUMAN_APPROVAL:Object.freeze({anchor:"approval_portal",label_key:"status.approval",task_asset_id:"task.approval"})});
 const taskRoutes=Object.freeze({
  "READY>RUNNING":Object.freeze(["task_lane_ready","task_lane_lower","task_lane_engineering"]),
  "RUNNING>VERIFYING":Object.freeze(["task_lane_engineering","task_lane_lower","task_lane_test"]),
  "VERIFYING>REVIEWING":Object.freeze(["task_lane_test","task_lane_review"]),
  "RUNNING>BLOCKED":Object.freeze(["task_lane_engineering","task_lane_lower","task_lane_recovery"]),
  "VERIFYING>BLOCKED":Object.freeze(["task_lane_test","task_lane_recovery"]),
  "REVIEWING>BLOCKED":Object.freeze(["task_lane_review","task_lane_recovery"]),
  "BLOCKED>RUNNING":Object.freeze(["task_lane_recovery","task_lane_lower","task_lane_engineering"])
 });
 return Object.freeze({id:`office_flat_2d_${variant}_v1`,theme_id:"soft_office_theme_v1",variant,scene:Object.freeze({...scene,floor_polygon:polygon(8,8,scene.width-16,scene.height-16),wall_height:0}),departments:DEPARTMENTS,department_regions:Object.freeze(departmentRegions),operational_zones:Object.freeze(operationalZones),anchors:Object.freeze(anchors),workstations:Object.freeze(workstations),employee_layout:EMPLOYEES,zones,task_routes:taskRoutes,paths:Object.freeze({main_corridor:Object.freeze(["office_entry","corridor_west","corridor_center","corridor_east"]),task_flow:Object.freeze(["task_queue","engineering_entry","test_portal","review_portal"])}),environment:Object.freeze(environment),viewport:Object.freeze({MOBILE_PORTRAIT:Object.freeze({zoom:1,x:0,y:0}),MOBILE_LANDSCAPE:Object.freeze({zoom:1,x:0,y:0}),TABLET:Object.freeze({zoom:.98,x:0,y:0}),DESKTOP:Object.freeze({zoom:.97,x:0,y:0})})});
}
const OFFICE_LAYOUT_FLAT_DESKTOP=makeLayout("desktop"),OFFICE_LAYOUT_FLAT_MOBILE=makeLayout("mobile"),OFFICE_LAYOUT_FLAT_V1=OFFICE_LAYOUT_FLAT_DESKTOP;
function layoutForViewport(width,height){return width<=600&&height>=width?OFFICE_LAYOUT_FLAT_MOBILE:OFFICE_LAYOUT_FLAT_DESKTOP}
function validateLayout(layout,assetIds){Base.validateLayout(layout,assetIds);if(!["desktop","mobile"].includes(layout.variant))throw Error("flat layout variant가 없습니다.");for(const region of [...layout.department_regions,...layout.operational_zones])if(![region.x,region.y,region.w,region.h].every(Number.isFinite))throw Error(`flat room geometry가 잘못되었습니다: ${region.id}`);for(const ws of Object.values(layout.workstations))if(!ws.task_anchor||!layout.anchors[ws.task_anchor])throw Error(`workstation ${ws.id}의 Task anchor가 없습니다.`);for(const[key,nodes]of Object.entries(layout.task_routes||{})){if(!/^[A-Z_]+>[A-Z_]+$/.test(key)||!Array.isArray(nodes))throw Error(`Task 이동 경로가 잘못되었습니다: ${key}`);for(const node of nodes)if(!layout.anchors[node])throw Error(`Task 이동 경로 ${key}의 anchor가 없습니다: ${node}`)}return true}
return{OFFICE_LAYOUT_V1:OFFICE_LAYOUT_FLAT_V1,OFFICE_LAYOUT_FLAT_V1,OFFICE_LAYOUT_FLAT_DESKTOP,OFFICE_LAYOUT_FLAT_MOBILE,WORKSTATION_SPECS:Object.freeze(workstationSpecs("desktop")),WORKSTATION_SPECS_DESKTOP:Object.freeze(workstationSpecs("desktop")),WORKSTATION_SPECS_MOBILE:Object.freeze(workstationSpecs("mobile")),layoutForViewport,validateLayout,anchor:Base.anchor,resolvePosition:Base.resolvePosition,actorPath:Base.actorPath};
});
