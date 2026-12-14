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
        self.assertFalse(valid_session(password,token,1000+TTL))
        self.assertFalse(valid_session(password,"",1000))
