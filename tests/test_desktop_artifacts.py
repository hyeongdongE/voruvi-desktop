import io
import tempfile
import struct
import unittest
import zipfile
from pathlib import Path

from desktop_engine.artifacts import inspect_bytes, LIMIT
from desktop_engine.service import DesktopEngine, EngineError


def checks(result):
    return {row['id']: row['status'] for row in result['checks']}


def package(parts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class ArtifactCheckTests(unittest.TestCase):
    def test_csv_column_counts(self):
        result = inspect_bytes('이름,값\r\n가,1\r\n나,2,3\r\n'.encode(), '.csv')
        self.assertEqual(checks(result), {'utf8': 'PASS', 'table_parse': 'PASS', 'table_columns': 'FAIL'})
        self.assertEqual(result['facts'], {'rows': 3, 'columns': 2, 'inconsistentRows': 1})
        self.assertEqual(result['contentAssessment'], 'NOT_RUN')
        self.assertNotIn('가', str(result))
        self.assertEqual(checks(inspect_bytes(b'a,b\n"hello, world",2\n', '.csv'))['table_columns'], 'PASS')

    def test_json_and_text(self):
        self.assertEqual(checks(inspect_bytes(b'{"a":1}', '.json'))['json_syntax'], 'PASS')
        self.assertEqual(checks(inspect_bytes(b'{"a":NaN}', '.json'))['json_syntax'], 'FAIL')
        self.assertEqual(checks(inspect_bytes(b'\xff', '.txt'))['utf8'], 'FAIL')

    def test_office_required_parts_only(self):
        for suffix, name, root in [('.docx', 'word/document.xml', 'document'), ('.xlsx', 'xl/workbook.xml', 'workbook'), ('.pptx', 'ppt/presentation.xml', 'presentation')]:
            with self.subTest(suffix=suffix):
                data = package({'[Content_Types].xml': '<Types/>', name: f'<{root}/>'})
                result = inspect_bytes(data, suffix)
                self.assertEqual([checks(result)[k] for k in ('office_package','office_parts','office_content_types','office_main_part')], ['PASS']*4)
                self.assertNotEqual(result['checks'][-1]['status'],'PASS')
                self.assertEqual(result['contentAssessment'], 'NOT_RUN')
                self.assertEqual(checks(inspect_bytes(package({'[Content_Types].xml': '<Types/>'}), suffix))['office_parts'], 'FAIL')
        self.assertEqual(checks(inspect_bytes(b'not a package', '.docx'))['office_read'], 'UNVERIFIED')

    def test_pdf_markers_and_limits(self):
        self.assertEqual(checks(inspect_bytes(b'%PDF-1.7\n%%EOF\n', '.pdf')), {'pdf_header': 'PASS', 'pdf_end_marker': 'PASS'})
        self.assertEqual(checks(inspect_bytes(b'%PDF-1.7', '.pdf'))['pdf_end_marker'], 'FAIL')
        self.assertEqual(inspect_bytes(b'%PDF-1.7\n%%EOF', '.pdf')['contentAssessment'], 'NOT_RUN')
        with self.assertRaises(ValueError): inspect_bytes(b'a', '.exe')
        with self.assertRaises(ValueError): inspect_bytes(b'a' * (LIMIT+1), '.txt')

    def test_png_reports_dimensions_only(self):
        data = b'\x89PNG\r\n\x1a\n' + b'\x00\x00\x00\rIHDR' + struct.pack('>II', 1080, 1920) + bytes(9)
        result = inspect_bytes(data, '.png')
        self.assertEqual(result['facts'], {'width': 1080, 'height': 1920})
        self.assertEqual(result['contentAssessment'], 'NOT_RUN')
        self.assertEqual(checks(inspect_bytes(b'not png', '.png'))['png_header'], 'FAIL')

    def test_engine_returns_metadata_without_content_and_preserves_original(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            engine = DesktopEngine(root/'profile')
            file = root/'sample.csv'
            original = b'private,number\nsecret,1\n'
            file.write_bytes(original)
            result = engine.dispatch('artifact.inspect', {'path': str(file)})
            self.assertEqual(result['name'], file.name)
            self.assertEqual(file.read_bytes(), original)
            self.assertNotIn(str(file), str(result))
            self.assertNotIn('secret', str(result))
            self.assertEqual(result['contentAssessment'], 'NOT_RUN')
            with self.assertRaises(EngineError): engine.dispatch('artifact.inspect', {'path': 'sample.csv'})
            with self.assertRaises(EngineError): engine.dispatch('artifact.inspect', {'path': str(file), 'unexpected': True})
