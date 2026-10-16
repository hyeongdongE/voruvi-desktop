(function(root,factory){"use strict";const api=factory();if(typeof module!=="undefined"&&module.exports)module.exports=api;root.AIOffice2DTheme=api})(typeof globalThis!=="undefined"?globalThis:this,function(){"use strict";
const THEMES=Object.freeze({
 soft_office_theme_v1:Object.freeze({id:"soft_office_theme_v1",canvas:"#e9e4dc",selection:"rgba(216,157,62,.78)",nameplate:"rgba(42,49,45,.92)",nameplateText:"#fff8e8",attention:"rgba(173,76,54,.86)",ambient:"rgba(255,218,155,.055)"}),
 test_cool_theme:Object.freeze({id:"test_cool_theme",canvas:"#dce6e8",selection:"rgba(67,126,148,.78)",nameplate:"rgba(30,49,58,.92)",nameplateText:"#f4fbff",attention:"rgba(157,74,74,.86)",ambient:"rgba(140,205,220,.05)"})
});
function resolveTheme(id){const theme=THEMES[id];if(!theme)throw Error(`알 수 없는 오피스 테마: ${id}`);return theme}
return{THEMES,resolveTheme};
});
