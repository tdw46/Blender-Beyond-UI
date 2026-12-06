import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from tools.build_portable_bridge import thread_declaration, vendor_record


class NativeBuilderTests(unittest.TestCase):
    def test_exact_header_linkage(self):
        for name, text, expected in (
            ('BLI_threads.h', 'extern "C" {\nint BLI_thread_is_main(void);\n}',
             'extern "C" int BLI_thread_is_main(void);'),
            ('BLI_threads.h', 'int BLI_thread_is_main();', 'int BLI_thread_is_main();'),
            ('BLI_threads.hh', 'int BLI_thread_is_main();', 'int BLI_thread_is_main();'),
        ):
            with self.subTest(name=name, text=text), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                path = root / 'source/blender/blenlib' / name
                path.parent.mkdir(parents=True)
                path.write_text(text)
                self.assertEqual(thread_declaration(root), expected)
                path.write_text('bool BLI_thread_is_main();')
                with self.assertRaisesRegex(ValueError, 'Missing main-thread'):
                    thread_declaration(root)

    def test_vendor_edits_rejected_before_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'source.py'
            source.write_bytes(b'original')
            record = {'files': {'source.py': hashlib.sha256(b'original').hexdigest()}}
            (root / 'vendor-record.json').write_text(json.dumps(record))
            self.assertEqual(vendor_record(root), record)
            source.write_bytes(b'edited')
            with self.assertRaisesRegex(ValueError, 'reconcile provenance'):
                vendor_record(root)


if __name__ == '__main__':
    unittest.main()
