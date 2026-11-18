// Window visibility only: never changes runtime permissions, budgets, tasks or Provider dispatch.
class BackgroundWindow{
 constructor({window,createTray,quit,isQuitting=()=>false}){Object.assign(this,{window,createTray,quit,isQuitting});this.enabled=false;this.loaded=false;this.failed=false;this.pendingClose=false;this.tray=null;this.queue=Promise.resolve();}
 show(){this.pendingClose=false;if(!this.window||this.window.isDestroyed())return;if(this.window.isMinimized())this.window.restore();this.window.show();this.window.focus();}
 ensureTray(){if(!this.tray)this.tray=this.createTray({show:()=>this.show(),quit:()=>this.quit()});if(!this.tray)throw Error('작업 표시줄 아이콘을 준비하지 못했어요. 창을 계속 열어 주세요.');}
 restore(preferences){if(this.loaded)return;const wanted=preferences?.background_on_close===true;if(wanted)this.ensureTray();this.enabled=wanted;this.loaded=true;this.failed=false;this.flushClose();}
 failInitialization(){this.failed=true;this.pendingClose=false;this.show();}
 flushClose(){if(!this.pendingClose||this.isQuitting())return;this.pendingClose=false;if(this.enabled&&this.tray)this.window.hide();else this.quit();}
 save(payload,persist){const work=this.queue.then(()=>this.apply(payload,persist));this.queue=work.catch(()=>{});return work;}
 async apply(payload,persist){
  const changed=Object.hasOwn(payload,'background_on_close'),wanted=changed?payload.background_on_close:this.enabled;
  if(changed&&typeof wanted!=='boolean')throw Error('백그라운드 실행 설정을 확인해 주세요.');
  const hadTray=!!this.tray;
  try{
   if(wanted)this.ensureTray();
   const saved=await persist(payload);
   if(changed){
    if(saved?.background_on_close!==wanted)throw Error('백그라운드 실행 설정을 저장하지 못했어요.');
    this.enabled=wanted;this.loaded=true;this.failed=false;
    if(!wanted&&this.tray){this.show();this.tray.destroy();this.tray=null;}
    this.flushClose();
   }else{this.restore(saved);if(saved.background_on_close!==undefined&&saved.background_on_close!==this.enabled)throw Error('실제 백그라운드 실행 상태를 다시 확인해 주세요.');}
   return saved;
  }catch(error){if(!hadTray&&this.tray){this.tray.destroy();this.tray=null;}throw error;}
 }
 close(event){event.preventDefault();if(this.isQuitting())return;if(!this.loaded&&!this.failed){this.pendingClose=true;return;}if(this.enabled&&this.tray)this.window.hide();else this.quit();}
 dispose(){this.tray?.destroy();this.tray=null;this.enabled=false;}
}
module.exports={BackgroundWindow};
