(function(root,factory){"use strict";const api=factory();if(typeof module!=="undefined"&&module.exports)module.exports=api;root.AIOffice2DRendererContract=api})(typeof globalThis!=="undefined"?globalThis:this,function(){"use strict";
const METHODS=Object.freeze(["renderScene","applyTransition","focusEntity","pause","resume","destroy"]);
function assertRendererAdapter(renderer){for(const method of METHODS)if(!renderer||typeof renderer[method]!=="function")throw Error(`Renderer Adapter 계약 누락: ${method}`);return renderer}
return{METHODS,assertRendererAdapter};
});
