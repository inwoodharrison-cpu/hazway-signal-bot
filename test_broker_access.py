import unittest
from broker_access import issue_session,valid_session,TTL

class BrokerAccessTests(unittest.TestCase):
    def test_private_session(self):
        password="test-only-long-password"
        token=issue_session(password,1000)
        self.assertTrue(valid_session(password,token,1000))
        self.assertFalse(valid_session("",token,1000))
        self.assertFalse(valid_session(password+"x",token,1000))
        self.assertFalse(valid_session(password,token+"x",1000))
        self.assertTrue(valid_session(password,token,1000+89*86400)); self.assertFalse(valid_session("another-long-password!",token,1000))
        self.assertFalse(valid_session(password,token,1000+TTL))
        self.assertFalse(valid_session(password,"",1000))

    def test_origin_and_form(self):
        from broker_access import valid_origin,form_token,valid_form_token,PUBLIC_ORIGIN
        self.assertTrue(valid_origin(PUBLIC_ORIGIN))
        for origin in ("null","http://hazway-signal-bot-production.up.railway.app",PUBLIC_ORIGIN+".example.com","https://evil.example"):
            self.assertFalse(valid_origin(origin))
        pw="test-only-long-password"
        token=form_token(pw,1000)
        self.assertTrue(valid_form_token(pw,token,1000))
        self.assertFalse(valid_session(pw,token,1000))
        self.assertFalse(valid_form_token(pw,token+"x",1000))
        self.assertFalse(valid_form_token(pw,token,1000+TTL))
