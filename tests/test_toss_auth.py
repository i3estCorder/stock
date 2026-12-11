import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import toss_api as m


class AuthTests(unittest.TestCase):
    def test_compressed_oauth_error(self):
        import gzip
        import io
        import urllib.error
        payload=gzip.compress(b'{"error":"invalid_client","error_description":"Client authentication failed."}')
        error=urllib.error.HTTPError('https://example.invalid',401,'Unauthorized',{'Content-Encoding':'gzip'},io.BytesIO(payload))
        with patch.object(m.urllib.request,'build_opener') as factory:
            factory.return_value.open.side_effect=error
            with self.assertRaisesRegex(ValueError,'invalid_client'):
                m.request('/oauth2/token',form={'client_id':'fake','client_secret':'fake'})

    def test_dotenv_without_keychain_or_oauth(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), patch.object(m, 'request') as req:
            path=Path(tmp)/'.env'
            path.write_text('# comment\nexport TOSS_ACCESS_TOKEN="Bearer fixture.token" # comment\n')
            self.assertEqual(m.token(path),'fixture.token')
            req.assert_not_called()

    def test_environment_precedence(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'TOSS_ACCESS_TOKEN':'env.token'}, clear=True):
            path=Path(tmp)/'.env';path.write_text('TOSS_ACCESS_TOKEN=file.token\n')
            self.assertEqual(m.token(path),'env.token')

    def test_missing_or_empty_never_issues_token(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), patch.object(m,'request') as req:
            path=Path(tmp)/'.env'
            for text in (None,'TOSS_ACCESS_TOKEN=\n','CLIENT_ID=fake\n'):
                if text is not None:path.write_text(text)
                with self.assertRaisesRegex(ValueError,'Set client_id'):
                    m.token(path)
            req.assert_not_called()

    def test_bad_quoting_does_not_echo_secret(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            path=Path(tmp)/'.env';path.write_text('TOSS_ACCESS_TOKEN="private-fixture\n')
            with self.assertRaises(ValueError) as ctx:m.token(path)
            self.assertNotIn('private-fixture',str(ctx.exception))

    def test_credentials_cache_expiry_and_permissions(self):
        import json
        import stat
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            path=Path(tmp)/'.env';path.write_text('client_id=fixture-id\nclient_secret=fixture-secret\n')
            cache=Path(tmp)/'cache'/'token.json'
            with patch.object(m,'request',return_value=dict(access_token='fixture.token',token_type='Bearer',expires_in=3600)) as req:
                self.assertEqual(m.token(path,cache),'fixture.token')
                self.assertEqual(m.token(path,cache),'fixture.token')
                self.assertEqual(req.call_count,1)
                self.assertEqual(req.call_args.kwargs['form']['client_id'],'fixture-id')
                self.assertEqual(stat.S_IMODE(cache.stat().st_mode),0o600)
                stored=json.loads(cache.read_text());stored['expires_at']=0;cache.write_text(json.dumps(stored))
                self.assertEqual(m.token(path,cache),'fixture.token')
                self.assertEqual(req.call_count,2)
                path.write_text('CLIENT_ID=new-id\nCLIENT_SECRET=fixture-secret\n')
                self.assertEqual(m.token(path,cache),'fixture.token')
                self.assertEqual(req.call_count,3)
                self.assertNotIn('fixture-secret',cache.read_text())

    def test_uppercase_credentials_and_corrupt_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            path=Path(tmp)/'.env';path.write_text('CLIENT_ID=fixture-id\nCLIENT_SECRET=fixture-secret\n')
            cache=Path(tmp)/'cache'/'token.json';cache.parent.mkdir();cache.write_text('invalid json')
            with patch.object(m,'request',return_value=dict(access_token='fixture.token',token_type='Bearer',expires_in=3600)) as req:
                self.assertEqual(m.token(path,cache),'fixture.token')
                self.assertEqual(req.call_count,1)


if __name__=='__main__':unittest.main()
