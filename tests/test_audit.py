import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from il_hp_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Israeli company number', 'Israel company number', 'il.hp', 'Mispar Hevra'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims(subject + ' is verified'), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate company number', 'We check registration number', 'We validate HP', 'We check IL'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate Israeli company number\n```\n~~~\ncheck il.hp\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.il.hp\nstdnum.il.hp.validate(x)', 'import stdnum.il.hp as c\nc.is_valid(x)', 'from stdnum.il import hp as c\nc.validate(x)', 'from stdnum.il.hp import validate as v\nv(x)', 'validate_il_hp(x)', 'is_valid_il_hp(x)', 'check_israeli_company_number(x)', 'verify_israel_company_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.il.hp import validate as v\nv = other\nv(x)', 'from stdnum.il import hp as c\nc = other\nc.validate(x)', 'validate_il_hp = other\nvalidate_il_hp(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.il.idnr', 'stdnum.ie.vat', 'stdnum.is_.kennitala', 'stdnum.luhn', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in ('import %s\n%s.validate(x)' % (module, module), 'import %s as c\nc.is_valid(x)' % module, 'from %s import validate as validate_il_hp\nvalidate_il_hp(x)' % module, 'from %s import %s as c\nc.validate(x)' % (package, name)):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Israeli company number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.il.hp import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'il_hp_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-il-hp-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Israeli company number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.il.hp import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-il-hp-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Israeli company number.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'il_hp_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'il_hp_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.il import hp
        for name in ('compact', 'validate', 'is_valid', 'format'):
            self.assertTrue(callable(getattr(hp, name)))
        for name in ('checksum', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'convert'):
            self.assertFalse(hasattr(hp, name), name)

    def test_compact_and_format(self):
        from stdnum.il import hp
        for value, expected in ((' 5161 79157 ', '516179157'), ('516-179-157', '516179157'), ('', ''), ('516_179157', '516_179157'), ('516.179157', '516.179157'), ('+516179157', '+516179157'), ('IL516179157', 'IL516179157'), ('abc', 'abc')):
            with self.subTest(value=value):
                self.assertEqual(hp.compact(value), expected)
                self.assertEqual(hp.format(value), expected)

    def test_valid_and_errors(self):
        from stdnum.il import hp
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidComponent, InvalidChecksum
        for value, expected in (('516179157', '516179157'), ('510000003', '510000003'), ('520000001', '520000001'), ('590000006', '590000006'), ('516 179 157', '516179157'), ('516-179-157', '516179157'), ('５１６１７９１５７', '516179157')):
            with self.subTest(value=value):
                self.assertEqual(hp.validate(value), expected)
                self.assertTrue(hp.is_valid(value))
        cases = ((InvalidLength, ('', ' ', '51617915', '5161791570', '516_179157', '516.179157', '+516179157', 'IL516179157')), (InvalidFormat, ('000000000', '51a179157')), (InvalidComponent, ('416179157',)), (InvalidChecksum, ('516179150', '500000000')))
        for error, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        hp.validate(value)
                    self.assertFalse(hp.is_valid(value))
