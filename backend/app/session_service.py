# backend/app/session_service.py
import uuid
import time


class InMemorySessionService:
    def __init__(self):
        self.sessions = {}

    def create(self, user_meta=None):
        sid = str(uuid.uuid4())
        self.sessions[sid] = {
            "created_at": time.time(),
            "user": user_meta or {},
            "history": []
        }
        return sid

    def get(self, sid):
        return self.sessions.get(sid)

    def update(self, sid, data):
        if sid in self.sessions:
            self.sessions[sid].update(data)
            return True
        return False


# Singleton instance
session_service = InMemorySessionService()
