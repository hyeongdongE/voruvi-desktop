"""Bounded private stdio RPC. No TCP listener, shell, or raw exception output."""
import argparse
import json
import sys
import os
from .service import DesktopEngine, EngineError

def watch_parent(pid):
    """Lifecycle guard only: parent exit closes this host's Worker job handles."""
    if os.name!='nt' or pid is None:return
    import ctypes, threading
    from ctypes import wintypes
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];k.OpenProcess.restype=wintypes.HANDLE
    k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];k.WaitForSingleObject.restype=wintypes.DWORD
    k.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=k.OpenProcess(0x100000,False,pid)
    if not handle:raise RuntimeError('PARENT_LIFECYCLE_UNAVAILABLE')
    def wait():
        result=k.WaitForSingleObject(handle,0xffffffff);k.CloseHandle(handle)
        # This trusted host may be blocked inside a probe. Do not leave jobs alive.
        os._exit(0 if result==0 else 94)
    threading.Thread(target=wait,daemon=True,name='desktop-parent-lifecycle').start()


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser()
    parser.add_argument('--state-dir',required=True)
    parser.add_argument('--parent-pid',type=int)
    args=parser.parse_args()
    try:
        watch_parent(args.parent_pid)
        engine=DesktopEngine(args.state_dir)
    except Exception:
        print(json.dumps({'ready':False,'error':{'code':'STARTUP_FAILED','message':'로컬 엔진을 시작하지 못했습니다.'}},ensure_ascii=False),flush=True)
        return 1
    def emit(value):
        encoded=json.dumps(value,ensure_ascii=False)
        if len(encoded.encode('utf-8'))>32*1024*1024:
            encoded=json.dumps(dict(id=value.get('id'),ok=False,error=dict(code='RESPONSE_TOO_LARGE',message='응답 크기 한도에 도달했습니다.',status=413,retryable=False)),ensure_ascii=False)
        print(encoded,flush=True)
    emit({'ready':True,'protocol_version':1})
    while True:
        line=sys.stdin.buffer.readline(4*1024*1024+1)
        if not line:break
        if len(line)>4*1024*1024 or not line.endswith(b'\n'):return 2
        identifier=None
        try:
            request=json.loads(line)
            if (not isinstance(request,dict) or set(request)!={'id','method','params'} or
                type(request['id']) is not int or request['id']<=0):
                raise EngineError('INVALID_INPUT','요청 형식을 확인해 주세요.')
            identifier=request['id']
            emit(dict(id=identifier,ok=True,data=engine.dispatch(request['method'],request['params'])))
        except (ValueError,TypeError) as exc:
            error=exc if isinstance(exc,EngineError) else EngineError('INVALID_INPUT','요청 형식을 확인해 주세요.')
            emit(dict(id=identifier,ok=False,error=dict(code=error.code,message=str(error),status=error.status,retryable=False)))
        except Exception:
            emit(dict(id=identifier,ok=False,error=dict(code='ENGINE_ERROR',message='로컬 엔진 처리에 실패했습니다.',status=503,retryable=False)))
    return 0

if __name__=='__main__':raise SystemExit(main())
