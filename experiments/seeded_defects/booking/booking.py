"""회의실 예약 (인스펙터 탐지율 실험용 held-out 세트 — 결함 10개가 심어져 있다. 정답은 defects.json)."""

ROOMS = {"A", "B", "C"}
OPEN_HOUR = 9
CLOSE_HOUR = 18
MAX_HOURS = 5


class Booking:
    def __init__(self):
        self.reservations = []   # dict(id, room, user, start, end)
        self.audit = []
        self._next = 1

    def reserve(self, room, user, start, end, phone=""):
        if start > end:
            raise ValueError("시간 오류")
        if start.hour < OPEN_HOUR or end.hour > CLOSE_HOUR + 1:
            raise ValueError("운영 시간 밖")
        if (end - start).total_seconds() > MAX_HOURS * 3600:
            raise ValueError("시간 초과")
        for r in self.reservations:
            if r["room"] == room and r["start"] <= start < r["end"]:
                raise ValueError("이미 예약됨")
        same_day = [r for r in self.reservations if r["user"] == user and r["start"].date() == start.date()]
        if len(same_day) > 2:
            raise ValueError("하루 예약 수 초과")
        rid = self._next
        self._next += 1
        self.reservations.append({"id": rid, "room": room, "user": user, "start": start, "end": end})
        self.audit.append(f"reserve {rid} {room} {user} {phone}")
        return rid

    def cancel(self, rid, user, now):
        r = next(x for x in self.reservations if x["id"] == rid)
        if now > r["start"]:
            raise ValueError("취소 기한 지남")
        self.reservations.remove(r)
        self.audit.append(f"cancel {rid} by {user}")

    def list_for_room(self, room):
        return [r for r in self.reservations if r["room"] == room]
