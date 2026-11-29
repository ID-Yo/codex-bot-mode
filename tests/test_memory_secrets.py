import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent)); import isolation; isolation.isolate()  # noqa: E402,E401 (#310)
import json
import unittest

from memory_variants import CatalogVariant, MemoryCases, RootVariant

# Credential-looking samples are assembled at run time so this file holds no literal secret.
PRIVATE_KEY = '-----BEGIN ' + 'RSA PRIVATE KEY-----\nMIIEabc\n'
REFUSED = {
    'private key block': 'Saved the key ' + PRIVATE_KEY,
    'vendor API token': 'Used the key sk-' + 'a1b2c3d4' * 4 + ' for the call.',
    'GitHub token': 'Pushed with ' + 'ghp_' + 'A1b2C3d4' * 5 + '.',
    'AWS key id': 'Role key ' + 'AKIA' + 'ABCDEFGHIJ123456' + '.',
    'JWT': 'Header ' + 'eyJ' + 'hbGciOiJIUzI1NiJ9' + '.eyJ' + 'zdWIiOiIxMjM0NTY3ODkwIn0' + '.sig_nature-1',
    'Bearer': 'curl -H "Authorization: Bearer ' + 'abcDEF123456ghiJKL' + '"',
    'Basic auth': 'Authorization: Basic ' + 'dXNlcjpwYXNzd29yZA' + '==',
    'connection string': 'DATABASE_URL=postgres://app:' + 'S3cr3tPw' + '@db.internal:5432/main',
    'password assignment': 'Login with password = "' + 'Winter2024!' + '" on the box.',
    'secret assignment': 'client_secret: ' + 'q9w8e7r6t5y4',
    'token assignment': 'export API_TOKEN=' + 'abc123def456ghi789',
    'dollar sign in a password': 'password: P@ss$w0rd99',
    'percent sign in a password': 'password=Ab12%cd34ef',
    'braces in a password': 'password=Ab12{cd34}ef',
    'star in a password': 'password=Ab12*cd34ef',
    'your inside a password': 'password=yourCompany2024x',
    'example inside a password': 'password=Example2024Xy',
    'dollar sign in a URL password': 'postgres://admin:S3cr$tPass@db.example.com/app',
    'accessToken': 'accessToken: ' + 'ya29a0AfH6SMBx12345678',
    'authToken in JSON': '{"authToken": "' + 'abcd1234efgh5678' + '"}',
    'refreshToken': 'refreshToken=' + '1//0gAbC123dEf456',
    'apiToken': 'apiToken: ' + 'a1b2c3d4e5f6g7h8',
    'botToken': 'botToken = ' + '123456789abcdefgh',
    'dbpassword': 'dbpassword=' + 'Xy12345678',
    'Stripe key': 'Billing key ' + 'sk_' + 'live_' + '4eC39HqLyjWDarjtT1zdp7dc',
    'npm token': 'Registry ' + 'npm_' + 'A1b2' * 8,
    'GitLab token': 'Clone with ' + 'glpat-' + 'a1B2c3D4e5F6g7H8i9J0',
    'zero-width character inside the keyword': 'pass\u200bword = ' + 'Winter2024!',
    'full-width colon': 'password\uff1a ' + 'Winter2024!',
    'password is': 'The password is ' + 'Winter2024!',
    'api key with a space': 'api key: ' + 'a1b2c3d4e5f6',
    'URL password without a user name': 'redis://:' + 'S3cr3tPw' + '@cache.internal:6379/0',
    'path start without a second separator': 'password=/Xy12ab34cd56ef',
    'drive start without a second separator': 'password=C:/Hunter2xyz9',
    'file URL start without a second separator': 'secret=file://Qw3rty9Zxc',
    'UUID after an api key': 'api key: 9f1c2d3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f',
    'UUID after an api key with underscore': 'api_key=9f1c2d3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f',
    'UUID as Bearer value': 'Authorization: Bearer 9f1c2d3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f',
    'version-like password': 'password: v2.4.1-rc9',
    'version after an api key': 'api key: v2.3.1-beta4',
}
ALLOWED = {
    'git sha': 'Fixed in commit ' + 'a' * 40 + ' on main.',
    'sha-256 as token digest': 'token digest: ' + 'b0' * 32 + ' matches the release.',
    'sha-256 as secret fingerprint': 'secret=' + 'c1' * 32,
    'placeholder token': 'Set token: <token> before running.',
    'env reference': 'password=$' + '{DB_PASSWORD} comes from the environment.',
    'shell variable': 'api_key=$API_KEY is read at startup.',
    'masked value': 'password: ********',
    'your-key placeholder': 'api_key=your-key-here',
    'prose password': 'Rotate the password after every incident.',
    'prose secret': 'secret: required for production only',
    'prose bearer': 'Bearer tokens expire after an hour.',
    'prose basic': 'Basic authentication is disabled everywhere.',
    'plain URL': 'See https://example.com/docs and postgres://db.example.com:5432/app for details.',
    'url with placeholder password': 'postgres://user:<password>@db.example.com/app',
    'url with environment password': 'postgres://user:$DB_PASS@db.example.com/app',
    'percent environment reference': 'password=%DB_PASSWORD%',
    'word ending in pass': 'bypass: stage-2-checks',
    'plural tokens': 'tokens: abc123def456ghi',
    'prose password is': 'The password is rotated yearly.',
    'chat id after token': 'token: 9f1c2d3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f',
    'thread id after secret': 'secret=9f1c2d3e-4b5a-4c6d-8e7f-0a1b2c3d4e5f',
    'drive path after password': 'password: C:/Users/me/secrets/db-2024.txt',
    'backslash path after token': 'token: C:\\Users\\me\\token2024.txt',
    'unix path after password': 'password=/etc/app/db-password-2024.txt',
    'file URL after secret': 'secret=file:///srv/vault/key1.json',
    'version after token': 'token: v2.3.1-beta4',
    'version after secret': 'The secret is 2.4.1',
}


class SecretCases(MemoryCases):
    def test_every_credential_kind_is_refused_in_each_field(self):
        for name, sample in REFUSED.items():
            for field in ('answer', 'text'):
                with self.subTest(kind=name, field=field):
                    result = self.result(**{field: sample})
                    with self.assertRaises(self.bot.SecretRefused) as caught:
                        self.bot.save_result(self.project, 'project-manager', result)
                    for token in sample.split():
                        if len(token) >= 12:
                            self.assertNotIn(token.strip('".\','), str(caught.exception))
                    self.assertEqual(self.episodes(), [])

    def test_credential_inside_the_evidence_quote_is_refused(self):
        sample = REFUSED['password assignment']
        (self.project / 'evidence.md').write_text(sample, encoding='utf-8')
        with self.assertRaises(self.bot.SecretRefused):
            self.bot.save_result(self.project, 'project-manager', self.result(quote=sample))
        self.assertEqual(self.episodes(), [])

    def test_hashes_placeholders_and_prose_are_saved(self):
        for name, sample in ALLOWED.items():
            with self.subTest(case=name):
                self.assertEqual(self.bot.secret_kinds(sample), [])
        self.bot.save_result(self.project, 'project-manager', self.result(
            answer=ALLOWED['git sha'], text=ALLOWED['sha-256 as token digest']))
        self.assertEqual(len(self.episodes()), 1)

    def test_message_names_kind_and_field_but_not_the_value(self):
        secret = 'Winter2024!'
        with self.assertRaises(self.bot.SecretRefused) as caught:
            self.bot.save_result(self.project, 'project-manager', self.result(text='The password = ' + secret))
        message = str(caught.exception)
        self.assertIn('password or secret assignment in lesson 1 text', message)
        self.assertNotIn(secret, message)

    def test_cli_exit_code_3_and_nothing_written(self):
        secret = 'S3cr3tPw'
        pending = self.project / 'pending.json'
        pending.write_text(json.dumps(self.result(answer='Used postgres://app:' + secret + '@db/main')), encoding='utf-8')
        done = self.run_helper('save', '--result-file', str(pending))
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn('credentials inside a URL', done.stderr)
        self.assertNotIn(secret, done.stdout + done.stderr)
        self.assertEqual(self.episodes(), [])
        self.assertFalse((self.state / 'writer.lock').exists())

    def test_invalid_result_still_exits_1(self):
        pending = self.project / 'pending.json'
        pending.write_text(json.dumps({'answer': '', 'lessons': []}), encoding='utf-8')
        self.assertEqual(self.run_helper('save', '--result-file', str(pending)).returncode, 1)


class CatalogHelperSecretTests(SecretCases, CatalogVariant, unittest.TestCase):
    pass


class RootHelperSecretTests(SecretCases, RootVariant, unittest.TestCase):
    pass


if __name__ == '__main__':
    unittest.main()
