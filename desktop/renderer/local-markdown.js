(function(root){
 'use strict';const I=globalThis.SupervisorI18n||{text:v=>v,fragment:v=>v,labels:v=>v,html:(s,...v)=>s.reduce((o,p,i)=>o+p+(i<v.length?v[i]:''),'')};const escape=root.SupervisorModel.escape,cache=new Map();
 const md=typeof root.markdownit==='function'?root.markdownit({html:false,linkify:false,typographer:false,breaks:true}):null;
 if(md){
  md.validateLink=url=>{try{const u=new URL(url);return ['https:','http:'].includes(u.protocol)&&!u.username&&!u.password;}catch{return false;}};
  md.renderer.rules.image=(tokens,index)=>I.html`<span class="local-image-reference">이미지: ${escape(tokens[index].content||I.text('첨부 이미지'))} (자동 로딩 안 함)</span>`;
  md.renderer.rules.fence=(tokens,index,_options,env)=>{const token=tokens[index],language=token.info.trim().split(/\s+/)[0];return I.html`<div class="local-code"><div class="local-code-heading"><span>${escape(language||I.text('코드'))}</span><button type="button" data-action="local-copy-code" data-testid="local-copy-code" data-message-id="${escape(env.messageId||'')}" data-code-index="${index}" aria-label="코드 복사">복사</button></div><pre><code>${escape(token.content)}</code></pre></div>`;};
 }
 function render(text,messageId){text=String(text||'');const old=cache.get(messageId);const language=globalThis.SupervisorI18n?.language;if(old?.text===text&&old.language===language)return old.html;const html=md?md.render(text,{messageId}):`<p>${escape(text).replace(/\n/g,'<br>')}</p>`;if(cache.size>=64)cache.delete(cache.keys().next().value);if(text.length<500000)cache.set(messageId,{text,html,language});return html;}
 root.SupervisorMarkdown=Object.freeze({render});
})(globalThis);
