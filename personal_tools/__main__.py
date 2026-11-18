"""Experimental private stdio entry. No network listener, shell or model dispatch."""
import argparse
import json
import sys
from .service import PersonalEngine
from .model import ToolError
from desktop_engine.__main__ import watch_parent


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(); parser.add_argument('--state-dir', required=True); parser.add_argument('--parent-pid', type=int)
    args = parser.parse_args()
    def emit(value):
        data = json.dumps(value, ensure_ascii=False, allow_nan=False)
        if len(data.encode('utf-8')) > 32 * 1024 * 1024:
            data = json.dumps({'id': value.get('id'), 'ok': False, 'error': {'code': 'RESPONSE_TOO_LARGE', 'message': '표시할 자료가 너무 큽니다.'}})
        print(data, flush=True)
    try:
        watch_parent(args.parent_pid); engine = PersonalEngine(args.state_dir)
    except Exception:
        emit({'ready': False}); return 1
    emit({'ready': True, 'protocol_version': 1})
    while True:
        line = sys.stdin.buffer.readline(4 * 1024 * 1024 + 1)
        if not line: break
        if len(line) > 4 * 1024 * 1024 or not line.endswith(b'\n'): return 2
        identifier = None
        try:
            request = json.loads(line, parse_constant=lambda v: (_ for _ in ()).throw(ValueError(v)))
            if type(request) is not dict or set(request) != {'id', 'method', 'params'} or type(request['id']) is not int or request['id'] <= 0:
                raise ToolError('요청 형식을 확인해 주세요.')
            identifier = request['id']; emit({'id': identifier, 'ok': True, 'data': engine.dispatch(request['method'], request['params'])})
        except (ToolError, TypeError, ValueError) as exc:
            emit({'id': identifier, 'ok': False, 'error': {'code': getattr(exc, 'code', 'INVALID_INPUT'), 'message': str(exc) if isinstance(exc, ToolError) else '입력 형식을 확인해 주세요.', 'retryable': False}})
        except Exception:
            emit({'id': identifier, 'ok': False, 'error': {'code': 'STORAGE_FAILED', 'message': '저장하지 못했습니다. 기존 자료를 유지했습니다. 최신 화면을 확인해 주세요.', 'retryable': False}})
    return 0


if __name__ == '__main__': raise SystemExit(main())
