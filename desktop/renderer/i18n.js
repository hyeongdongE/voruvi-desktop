(function(root){
 'use strict';
 const storageKey='voruvi.language',supported=new Set(['en','ko']);let language='en';
 try{const saved=root.localStorage?.getItem(storageKey);if(supported.has(saved))language=saved;}catch{}
 const catalog=()=>root.SupervisorEnglish||{};
 function text(value){if(language==='ko'||typeof value!=='string')return value;const messages=catalog();if(Object.hasOwn(messages,value))return messages[value];const body=value.trim();return body&&Object.hasOwn(messages,body)?value.match(/^\s*/)[0]+messages[body]+value.match(/\s*$/)[0]:value;}
 function trimmed(value){const leading=value.match(/^\s*/)[0],trailing=value.match(/\s*$/)[0],body=value.trim();return body?leading+text(body)+trailing:value;}
 const token=/\uFDD0(\d+)\uFDD1/g;
 function copy(value){const parts=value.split(/(\uFDD0\d+\uFDD1)/);return parts.map((part,index)=>{
  if(index%2)return part;let translated=trimmed(part);
  // Korean particles attach to names/counters; English words need a separator.
  // These boundaries belong to trusted UI copy, never to interpolated values.
  if(language==='en'&&translated!==part){if(index>0&&/^[A-Za-z0-9—]/.test(translated))translated=' '+translated;if(index+1<parts.length&&/[A-Za-z0-9]$/.test(translated))translated+=' ';}
  return translated;
 }).join('');}
 // Called only on trusted source literals BEFORE interpolation. User values,
 // escaped content, paths, IDs, source text and model messages never enter here.
 function fragment(value){return value.replace(/\b(aria-label|title|placeholder)="([^"]*)"/g,(_,name,value)=>`${name}="${copy(value)}"`).replace(/(^|>)([^<>]+)(?=<|$)/g,(_,prefix,value)=>prefix+copy(value));}
 function html(strings,...values){const skeleton=strings.reduce((out,part,index)=>out+part+(index<values.length?'\uFDD0'+index+'\uFDD1':''),'');return fragment(skeleton).replace(token,(_,index)=>String(values[index]));}
 function labels(value){if(!value||typeof value!=='object')return value;const prototype=Object.getPrototypeOf(value);if(!Array.isArray(value)&&prototype!==null&&Object.getPrototypeOf(prototype)!==null)return value;const result=Array.isArray(value)?[]:{};for(const key of Object.keys(value)){const item=value[key];if(typeof item==='string')Object.defineProperty(result,key,{enumerable:true,get:()=>text(item)});else result[key]=labels(item);}return result;}
 function setLanguage(value){if(!supported.has(value))throw new TypeError('Unsupported interface language');language=value;try{root.localStorage?.setItem(storageKey,value);}catch{}return value;}
 root.SupervisorI18n=Object.freeze({get language(){return language;},get locale(){return language==='ko'?'ko-KR':'en-US';},text,fragment,html,labels,setLanguage});
 if(root.document)root.document.documentElement.lang=language;
})(globalThis);
