"""Bounded, read-only structural checks for user-selected work products.

These observations are not task evidence or an assessment of content accuracy.
No file contents, filesystem paths, or AI requests leave the inspector.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import struct
import zipfile
from xml.etree import ElementTree

LIMIT = 16 * 1024 * 1024
OFFICE = {
    '.docx': ('word/document.xml', 'document'),
    '.xlsx': ('xl/workbook.xml', 'workbook'),
    '.pptx': ('ppt/presentation.xml', 'presentation'),
}
SUPPORTED = frozenset({'.txt', '.md', '.csv', '.tsv', '.json', '.pdf', '.png', *OFFICE})


def inspect_bytes(data: bytes, suffix: str, phrases=()) -> dict:
    if suffix not in SUPPORTED or not 0 < len(data) <= LIMIT:
        raise ValueError('Unsupported or oversized file')
    checks = []
    def check(key, ok):
        checks.append({'id': key, 'status': 'PASS' if ok else 'FAIL'})
    facts = {}
    matches = {}
    def search(chunks):
        for key, phrase in phrases:
            matches[key] = any(phrase in chunk for chunk in chunks)
    if suffix in OFFICE:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 1000:
                    raise ValueError('Package entry limit')
                names = [entry.filename for entry in entries]
                check('office_package', len(set(names)) == len(names))
                required, root = OFFICE[suffix]
                parts = [('[Content_Types].xml', 'Types'), (required, root)]
                if not all(name in names for name, _ in parts):
                    check('office_parts', False)
                else:
                    check('office_parts', True)
                    for name, tag in parts:
                        member = archive.getinfo(name)
                        if member.file_size > 2 * 1024 * 1024 or member.flag_bits & 1:
                            raise ValueError('XML part limit')
                        raw = archive.read(member)
                        # Refuse DTD/entity declarations rather than processing arbitrary XML.
                        decoded = raw.decode('utf-8-sig')
                        if '\x00' in decoded or '<!DOCTYPE' in decoded.upper() or '<!ENTITY' in decoded.upper():
                            raise ValueError('Unsupported XML')
                        element = ElementTree.fromstring(decoded)
                        check('office_content_types' if name == '[Content_Types].xml' else 'office_main_part', element.tag.rsplit('}', 1)[-1] == tag)
                facts['packageEntries'] = len(entries)
                if len(set(names))==len(names) and all(name in names for name,_ in parts):
                    try: _office_details(archive,suffix,facts,check,search)
                    except (ValueError, KeyError, UnicodeError, ElementTree.ParseError, OSError, RuntimeError):
                        checks.append({'id':'office_details','status':'UNVERIFIED'})
        except (zipfile.BadZipFile, OSError, UnicodeError, ValueError, ElementTree.ParseError, RuntimeError, NotImplementedError):
            checks.append({'id': 'office_read', 'status': 'UNVERIFIED'})
    elif suffix == '.pdf':
        check('pdf_header', data.startswith(b'%PDF-'))
        check('pdf_end_marker', data.rstrip().endswith(b'%%EOF'))
    elif suffix == '.png':
        valid = len(data) >= 33 and data[:8] == b'\x89PNG\r\n\x1a\n' and data[8:16] == b'\x00\x00\x00\rIHDR'
        check('png_header', valid)
        if valid:
            width, height = struct.unpack('>II', data[16:24])
            check('png_dimensions', 0 < width <= 2147483647 and 0 < height <= 2147483647)
            facts.update(width=width, height=height)
    else:
        try:
            content = data.decode('utf-8-sig')
        except UnicodeError:
            check('utf8', False)
        else:
            check('utf8', True)
            search([content])
            if suffix == '.json':
                try:
                    def reject(value): raise ValueError(value)
                    json.loads(content, parse_constant=reject)
                    check('json_syntax', True)
                except (ValueError, RecursionError):
                    check('json_syntax', False)
            elif suffix in ('.csv', '.tsv'):
                try:
                    rows = csv.reader(io.StringIO(content, newline=''), delimiter=',' if suffix == '.csv' else '\t', strict=True)
                    width = None
                    count = 0
                    inconsistent = 0
                    for row in rows:
                        if not row: continue
                        count += 1
                        if width is None: width = len(row)
                        elif len(row) != width: inconsistent += 1
                    check('table_parse', True)
                    check('table_columns', count > 0 and inconsistent == 0)
                    facts.update(rows=count, columns=width or 0, inconsistentRows=inconsistent)
                except (csv.Error, ValueError):
                    check('table_parse', False)
            else:
                facts['lines'] = len(content.splitlines())
    # Accurate for the selected snapshot only; never label the whole document verified.
    return {'format': suffix[1:].upper(), 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'checks': checks, 'facts': facts, 'contentAssessment': 'NOT_RUN', **({'literalMatches':matches} if phrases else {})}


def _office_details(archive, suffix, facts, check, search):
    """Read only selected XML parts with a cumulative expansion budget; no raw content returned."""
    import re
    budget = 8 * 1024 * 1024
    def root(name):
        nonlocal budget
        member = archive.getinfo(name)
        if member.file_size > min(budget, 2 * 1024 * 1024) or member.flag_bits & 1:
            raise ValueError('XML part limit')
        with archive.open(member) as stream:
            raw = stream.read(min(budget, 2 * 1024 * 1024) + 1)
        if len(raw) != member.file_size: raise ValueError('XML part mismatch')
        budget -= len(raw)
        decoded = raw.decode('utf-8-sig')
        if '\x00' in decoded or '<!DOCTYPE' in decoded.upper() or '<!ENTITY' in decoded.upper(): raise ValueError('Unsupported XML')
        return ElementTree.fromstring(decoded)
    def nodes(element, tag):
        return [node for node in element.iter() if node.tag.rsplit('}',1)[-1] == tag]
    if suffix == '.docx':
        doc = root('word/document.xml')
        paragraphs=nodes(doc,'p'); words=sum(len((n.text or '').split()) for n in nodes(doc,'t'))
        facts.update(paragraphs=len(paragraphs),tables=len(nodes(doc,'tbl')),words=words)
        sections=nodes(doc,'sectPr'); page_sizes=[]
        for section in sections:
            sizes=nodes(section,'pgSz')
            if len(sizes)!=1: break
            attrs={k.rsplit('}',1)[-1]:v for k,v in sizes[0].attrib.items()}
            try: page_sizes.append((int(attrs['w']),int(attrs['h'])))
            except (ValueError,KeyError):break
        if sections and len(page_sizes)==len(sections) and all(w>0 and h>0 for w,h in page_sizes):
            facts['sections']=len(sections); check('document_page_sizes_consistent',len(set(page_sizes))==1)
            if len(set(page_sizes))==1:
                facts.update(pageWidthMm=round(page_sizes[0][0]*25.4/1440),pageHeightMm=round(page_sizes[0][1]*25.4/1440))
        check('document_has_text', words>0)
        search([''.join(n.text or '' for n in nodes(p,'t')) for p in paragraphs])
    elif suffix == '.xlsx':
        book=root('xl/workbook.xml'); names=sorted(n for n in archive.namelist() if re.fullmatch(r'xl/worksheets/sheet[0-9]+\.xml',n))
        declared=len(nodes(book,'sheet'))
        check('worksheet_count',len(names)==declared and declared>0)
        if len(names)!=declared or not names: raise ValueError('Worksheet coverage unavailable')
        formulas=errors=missing=checked=mismatch=attempts=nonempty=sheetrows=0
        for name in names:
            sheet=root(name)
            sheetrows+=len(nodes(sheet,'row'))
            cells=nodes(sheet,'c')
            nonempty+=sum(bool(nodes(c,'v') or nodes(c,'is') or nodes(c,'f')) for c in cells)
            by_ref={c.attrib.get('r'):c for c in cells}
            for cell in cells:
                errors += cell.attrib.get('t')=='e'
                if nodes(cell,'f'):
                    formulas+=1
                    values=nodes(cell,'v')
                    missing+=not any(v.text not in (None,'') for v in values)
                    comparison=None
                    if attempts<100:
                        attempts+=1; comparison=_cached_sum(cell, by_ref, nodes)
                    if comparison is not None:
                        checked+=1; mismatch+=not comparison
        facts.update(sheets=declared,formulas=formulas,formulaErrors=errors,missingFormulaCache=missing,checkedSumFormulas=checked,worksheetRows=sheetrows,nonEmptyCells=nonempty)
        if checked:facts['sumMismatches']=mismatch
        check('worksheet_cached_errors',errors==0)
        if formulas: check('formula_cache_present',missing==0)
        if checked: check('cached_sum_matches',mismatch==0)
    elif suffix == '.pptx':
        deck=root('ppt/presentation.xml'); names=sorted(n for n in archive.namelist() if re.fullmatch(r'ppt/slides/slide[0-9]+\.xml',n))
        declared=len(nodes(deck,'sldId'))
        check('slide_count',len(names)==declared and declared>0)
        if len(names)!=declared or not names: raise ValueError('Slide coverage unavailable')
        words=0; outside=0; transforms=0; complete=True; text_chunks=[]
        sizes=nodes(deck,'sldSz'); dimensions=(int(sizes[0].attrib['cx']),int(sizes[0].attrib['cy'])) if sizes else None
        if dimensions and all(x>0 for x in dimensions):
            facts.update(slideWidthMm=round(dimensions[0]/36000),slideHeightMm=round(dimensions[1]/36000))
        for name in names:
            slide=root(name); words+=sum(len((n.text or '').split()) for n in nodes(slide,'t')); text_chunks.extend(''.join(n.text or '' for n in nodes(p,'t')) for p in nodes(slide,'p'))
            if not dimensions or nodes(slide,'grpSp'): complete=False; continue
            for shape in nodes(slide,'xfrm'):
                transforms+=1
                if shape.attrib.get('rot','0')!='0': complete=False; continue
                offset=nodes(shape,'off'); extent=nodes(shape,'ext')
                if len(offset)!=1 or len(extent)!=1: complete=False; continue
                x,y=(int(offset[0].attrib[k]) for k in ('x','y')); w,h=(int(extent[0].attrib[k]) for k in ('cx','cy'))
                outside+=x<0 or y<0 or x+w>dimensions[0] or y+h>dimensions[1]
        facts.update(slides=declared,words=words)
        search(text_chunks)
        if complete and transforms:
            facts['outOfBoundsShapes']=outside;check('slide_shape_bounds',outside==0)


def _cached_sum(cell, cells, nodes):
    """Compare one simple SUM formula with literal numeric cells, not an Excel recalculation."""
    import re
    from decimal import Decimal, InvalidOperation, localcontext
    forms=nodes(cell,'f'); vals=nodes(cell,'v')
    if len(forms)!=1 or len(vals)!=1 or not forms[0].text or not vals[0].text or cell.attrib.get('t','n')!='n': return None
    match=re.fullmatch(r'(?i)SUM\(\$?([A-Z]{1,3})\$?([1-9][0-9]{0,6}):\$?([A-Z]{1,3})\$?([1-9][0-9]{0,6})\)',forms[0].text.strip())
    if not match:return None
    def col(s):
        n=0
        for ch in s.upper(): n=n*26+ord(ch)-64
        return n
    def letters(n):
        out=''
        while n: n,r=divmod(n-1,26);out=chr(65+r)+out
        return out
    a,r,b,z=match.groups();a,b,r,z=col(a),col(b),int(r),int(z)
    if not (a<=b<=16384 and r<=z<=1048576 and (b-a+1)*(z-r+1)<=10000):return None
    try:
        with localcontext() as ctx:
            ctx.prec=40
            def number(value):
                if not value or len(value)>128:raise ValueError()
                n=Decimal(value)
                if not n.is_finite() or abs(n.adjusted())>300: raise ValueError()
                return n
            total=Decimal(0)
            for row in range(r,z+1):
                for column in range(a,b+1):
                    ref=cells.get(letters(column)+str(row))
                    if ref is None:continue
                    if nodes(ref,'f') or ref.attrib.get('t')=='e':return None
                    if ref.attrib.get('t','n')!='n':continue
                    v=nodes(ref,'v')
                    if v and v[0].text:total+=number(v[0].text)
            cached=number(vals[0].text)
            return abs(cached-total)<=max(Decimal('1e-9'),abs(total)*Decimal('1e-12'))
    except (InvalidOperation,ValueError,ArithmeticError):return None
