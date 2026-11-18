import base64
import unittest
from desktop_engine.service import DesktopEngine, EngineError


class ScheduleCsvInspectTests(unittest.TestCase):
    def inspect(self, data, name='input.csv'):
        return DesktopEngine.local_csv_inspect(None, {'files': [{'name': name, 'data': base64.b64encode(data).decode()}]})['files'][0]

    def test_values_change_but_order_types_and_encoding_are_pinned(self):
        a=self.inspect(b'order,amount\nA,10\n')
        b=self.inspect(b'order,amount\nB,20\nC,30\n')
        self.assertNotEqual(a['sha256'],b['sha256'])
        self.assertEqual(a['schemaHash'],b['schemaHash'])
        for data in (b'amount,order\n10,A\n',b'order,amount\nA,text\n',b'renamed,amount\nA,10\n'):
            self.assertNotEqual(a['schemaHash'],self.inspect(data)['schemaHash'])
        a=self.inspect('이름,금액\n홍길동,10\n'.encode('utf-8'))
        b=self.inspect('이름,금액\n홍길동,10\n'.encode('cp949'))
        self.assertNotEqual(a['schemaHash'],b['schemaHash'])

    def test_malformed_and_unsupported_data_never_get_a_schema(self):
        for data in (b'',b'a,a\n1,2\n',b'a,b\n1\n',b'a,b\n"unterminated,2\n',b'a\n\0\n',b'x'*(2*1024*1024+1)):
            with self.assertRaises(Exception):self.inspect(data)
        with self.assertRaises(EngineError):self.inspect(b'a\n1\n','input.xlsx')
        for value in ({'files':[]},{'files':[{'name':'x.csv','data':'%%%'}]},{'files':[],'path':'private'}):
            with self.assertRaises(EngineError):DesktopEngine.local_csv_inspect(None,value)


if __name__=='__main__':unittest.main()
