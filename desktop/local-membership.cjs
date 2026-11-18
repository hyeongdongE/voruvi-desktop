// Compatibility projection only. Legacy records are preserved; app features have no membership gate.
// Free app access never supplies Provider credentials, prepaid usage or execution permission.
function view(){return {tier:'FREE',label:'Voruvi',paid:false,source:'LOCAL_FREE',expiresAt:null,checkoutAvailable:false,price:{mode:'FREE',freeKRW:0,plusMonthlyKRW:null,providerIncluded:false,status:'ACTIVE'},managedAI:{available:false,status:'NOT_IMPLEMENTED',plannedProviderUsageIncluded:false},trialPolicy:'NONE',confirmedPlusBenefits:[],experiments:[],developmentAvailable:false,features:{composition:true,collaboration:true,modes:true,verification:true,rework:true,projectBrain:true,history:true,export:true,reusableRequests:true}};}
function developmentGrant(){throw Error('멤버십 기능은 중단됐어요. 모든 앱 기능을 무료로 이용할 수 있어요.');}
const expiryDelay=(expiry,now=Date.now())=>Number.isFinite(expiry)&&expiry>now?Math.min(expiry-now+10,2147483647):0;
module.exports={view,developmentGrant,expiryDelay};
