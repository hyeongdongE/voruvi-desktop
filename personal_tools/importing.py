"""Conservative CSV/XLSX import. Original source bytes remain in the private store."""
import csv
import datetime as dt
import io
import re
import zipfile
from xml.etree import ElementTree
from pathlib import PurePath
from .model import ToolError, require, identifier, canonical, MAX_ROWS, MAX_CELL

MAX_FILE = 2 * 1024 * 1024


def parse_source(name, data, sheet=None):
    require(isinstance(name, str) and len(name) <= 255 and type(data) is bytes and 0 < len(data) <= MAX_FILE, '빈 파일이거나 파일 크기가 2MB를 넘습니다.')
    suffix = PurePath(name).suffix.lower(); warnings = []; sheets = []
    require(suffix in {'.csv', '.xlsx'}, 'CSV 또는 XLSX 파일을 선택해 주세요.')
    if suffix == '.csv':
        try: decoded = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            try: decoded = data.decode('cp949'); warnings.append('CP949 한글 파일로 읽었습니다. 원본은 그대로 보관합니다.')
            except UnicodeDecodeError as exc: raise ToolError('UTF-8 또는 CP949 CSV로 저장한 파일을 선택해 주세요.') from exc
        require('\x00' not in decoded, '텍스트가 아닌 값이 포함되어 있습니다.')
        csv.field_size_limit(MAX_CELL)
        try:
            # Do not skip blank rows: even an empty record has a stable row ID.
            rows = []
            for row in csv.reader(io.StringIO(decoded, newline=''), strict=True):
                require(len(rows) <= MAX_ROWS, '최대 5000행을 지원합니다.')
                rows.append(row)
        except csv.Error as exc: raise ToolError('CSV의 따옴표와 셀 길이를 확인해 주세요.') from exc
        selected = None
    else:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                entries = z.infolist()
                require(len(entries) <= 1000 and sum(e.file_size for e in entries) <= 16 * 1024 * 1024, '압축을 푼 자료가 너무 큽니다.')
                require(all(not e.flag_bits & 1 for e in entries), '암호화된 문서는 지원하지 않습니다.')
                require(not any('vbaproject' in e.filename.lower() for e in entries), '매크로 문서는 지원하지 않습니다.')
                for e in entries:
                    if e.filename.lower().endswith(('.rels', '.xml')):
                        content = z.read(e)
                        markup = content.upper().replace(b'\x00', b'')
                        require(b'<!DOCTYPE' not in markup and b'<!ENTITY' not in markup, '외부 XML 정의는 지원하지 않습니다.')
                        if e.filename.lower().endswith('.rels') or e.filename.lower().startswith('xl/worksheets/'):
                            elements = ElementTree.fromstring(content).iter()
                            for element in elements:
                                require(element.tag.rsplit('}', 1)[-1] != 'f', '수식 셀은 지원하지 않습니다. 값으로 저장한 사본을 선택해 주세요.')
                                require(element.attrib.get('TargetMode', '').lower() != 'external', '외부 문서 연결이 포함되어 있습니다.')
            from openpyxl import load_workbook
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
            try:
                sheets = book.sheetnames; selected = sheet or sheets[0]
                require(selected in sheets, '시트를 다시 선택해 주세요.')
                ws = book[selected]
                # Read-only worksheets otherwise trust unverified <dimension> metadata.
                ws.reset_dimensions()
                rows = []
                logical_bytes = 0
                for cells in ws.iter_rows():
                    require(len(rows) <= MAX_ROWS and len(cells) <= 40, '최대 5000행과 40열을 지원합니다.')
                    record = []
                    for c in cells:
                        require(c.data_type != 'f', '수식 셀은 지원하지 않습니다. 값으로 저장한 사본을 선택해 주세요.')
                        value = c.value
                        if isinstance(value, (dt.datetime, dt.date)):
                            value = value.isoformat()
                            if isinstance(c.value, dt.datetime) and c.value.time() == dt.time(): value = c.value.date().isoformat()
                        if type(value) in (int, float) and isinstance(c.number_format, str) and re.fullmatch(r'0{2,20}', c.number_format):
                            value = str(int(value)).zfill(len(c.number_format))
                        record.append(value)
                    row_bytes = len(canonical(record).encode('utf-8'))
                    logical_bytes += row_bytes
                    require(row_bytes <= 160000 and logical_bytes <= 8 * 1024 * 1024, '반복 문자열을 포함한 실제 자료가 너무 큽니다. 작은 사본으로 나누어 가져와 주세요.', 'IMPORT_LIMIT')
                    rows.append(record)
            finally: book.close()
        except ToolError: raise
        except Exception as exc: raise ToolError('XLSX 문서를 읽지 못했습니다. 파일과 시트를 확인해 주세요.') from exc
    require(len(rows) >= 2 and 1 <= len(rows[0]) <= 40 and len(rows) - 1 <= MAX_ROWS, '제목 행과 자료가 필요합니다. 최대 5000행과 40열을 지원합니다.')
    headers = rows[0]
    require(all(isinstance(h, str) and h.strip() and len(h) <= 80 for h in headers), '첫 행에 빈칸 없이 열 이름을 적어 주세요.')
    require(len({h.strip() for h in headers}) == len(headers), '열 이름이 중복됩니다. 원본 사본에서 이름을 구분해 주세요.')
    width = len(headers); records = []
    for row in rows[1:]:
        if not row: row = [''] * width
        if suffix == '.xlsx' and len(row) < width: row = row + [None] * (width - len(row))
        require(len(row) == width, '행마다 열 수가 다릅니다. 자료를 삭제하지 않았습니다.')
        require(all(v is None or type(v) in (str, int, float, bool) for v in row), '지원하지 않는 셀 값입니다.')
        require(all(not isinstance(v, str) or len(v) <= MAX_CELL and '\x00' not in v for v in row), '셀 글자 수가 16000자를 넘거나 올바르지 않습니다.')
        records.append(row)
    fields = []; normalized = [[] for _ in records]
    for i, label in enumerate(headers):
        values = [r[i] for r in records]; nonempty = [v for v in values if v is not None and v != '']
        kind = 'text'; options = []
        literal = bool(re.search(r'전화|연락처|우편|코드|번호|phone|postal|zip|code|\bid\b', label, re.I))
        if nonempty and not literal:
            if all(type(v) is bool or isinstance(v, str) and v.lower() in {'true', 'false'} for v in nonempty): kind = 'boolean'
            elif all(is_number(v) for v in nonempty): kind = 'number'
            elif all(is_date(v) for v in nonempty): kind = 'date'
            elif re.search(r'사진|이미지|첨부|image|photo|attachment', label, re.I): kind = 'attachment'
            elif all(isinstance(v, str) for v in nonempty) and re.search(r'상태|분류|종류|중요도|장소|status|category', label, re.I) and len(set(nonempty)) <= 20:
                kind = 'choice'; options = list(dict.fromkeys(nonempty))
            elif any(isinstance(v, str) and len(v) > 200 for v in nonempty): kind = 'longtext'
            if kind == 'text' and re.search(r'날짜|일정|일$|date|수량|금액|quantity', label, re.I): warnings.append(f'{label}: 혼합 값이나 모호한 형식이 있어 문자로 유지합니다.')
        f = {'id': identifier(), 'label': label, 'type': kind}
        if options: f['options'] = options
        fields.append(f)
        for n, v in enumerate(values):
            if v is not None and v != '':
                if kind == 'number' and isinstance(v, str): v = float(v) if '.' in v else int(v)
                elif kind == 'boolean' and isinstance(v, str): v = v.lower() == 'true'
                elif kind in {'text', 'longtext', 'choice', 'attachment'} and not isinstance(v, str): v = str(v)
            normalized[n].append(v)
    duplicates = len(records) - len({__import__('json').dumps(r, ensure_ascii=False) for r in records})
    if duplicates: warnings.append(f'같은 내용의 행 {duplicates}개도 삭제하지 않고 가져옵니다.')
    empty = sum(all(v is None or v == '' for v in r) for r in records)
    if empty: warnings.append(f'빈 행 {empty}개도 유지합니다.')
    warnings.append('사진과 첨부는 참조 문자열로 보관하며 파일을 자동으로 열거나 전송하지 않습니다.')
    return {'fields': fields, 'rows': normalized, 'original': records, 'headers': headers, 'warnings': warnings, 'sheets': sheets, 'sheet': selected}


def is_number(value):
    import math
    if type(value) in (int, float): return math.isfinite(value) and abs(value) <= 10**12
    if not isinstance(value, str) or not re.fullmatch(r'-?(?:0|[1-9]\d*)(?:\.\d+)?', value): return False
    return math.isfinite(float(value)) and abs(float(value)) <= 10**12


def is_date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value): return False
    try: dt.date.fromisoformat(value); return True
    except ValueError: return False
