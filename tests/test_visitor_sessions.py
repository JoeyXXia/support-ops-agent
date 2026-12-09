import unittest

from fastapi import HTTPException

from apps.api.sessions import VISITOR_REQUESTS_PER_MINUTE, VISITOR_TTL, Sessions


class VisitorSessionTests(unittest.TestCase):
    def test_visitor_requests_expire_without_extending_lease(self):
        now = 0
        sessions = Sessions(clock=lambda: now)
        first = sessions.join_visitor(None)
        second = sessions.join_visitor(None)
        self.assertNotEqual(sessions.resolve(first).tenant_id, sessions.resolve(second).tenant_id)
        for _ in range(VISITOR_REQUESTS_PER_MINUTE):
            sessions.visitor_request(first)
        with self.assertRaises(HTTPException) as limited:
            sessions.visitor_request(first)
        self.assertEqual(limited.exception.status_code, 429)
        sessions.visitor_request(second)
        now = VISITOR_TTL - 1
        self.assertEqual(sessions.join_visitor(first), first)
        sessions.visitor_request(first)
        now = VISITOR_TTL
        with self.assertRaises(HTTPException) as expired:
            sessions.resolve(first)
        self.assertEqual(expired.exception.status_code, 401)
