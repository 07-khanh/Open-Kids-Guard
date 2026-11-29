"""Persisted boot-relative time; wall-clock edits cannot extend policy validity."""
from datetime import datetime, timedelta


class TrustedClock:
    def __init__(self, cache, *, elapsed, boot_id):
        self.cache, self.elapsed, self.boot_id = cache, elapsed, boot_id
        saved = cache.get('clock')
        self.anchor = datetime.fromisoformat(saved['anchor']) if saved else None
        self.tick = saved['tick'] if saved else elapsed()
        self.uncertain = not saved or saved['boot_id'] != boot_id or elapsed() < self.tick

    def now(self):
        if self.anchor is None:
            raise ValueError('authenticated time required')
        return self.anchor + timedelta(seconds=max(0, self.elapsed() - self.tick))

    def reconcile(self, trusted_time):
        if trusted_time.tzinfo is None:
            raise ValueError('aware trusted time required')
        if self.anchor and not self.uncertain and trusted_time < self.now() - timedelta(seconds=5):
            raise ValueError('server time rollback')
        self.anchor, self.tick, self.uncertain = trusted_time, self.elapsed(), False
        self.save()

    def save(self):
        if self.anchor is not None and not self.uncertain:
            instant = self.now()
            self.cache.put('clock', {'anchor': instant.isoformat(), 'tick': self.elapsed(), 'boot_id': self.boot_id})

    def expired(self, policy):
        # Across an ambiguous reboot no trustworthy TTL remains. Suspend
        # restrictions until authenticated reconciliation instead of renewing it.
        return self.uncertain or self.now() >= policy.expires_at
