"""Authenticated domain observations decorate measured foreground time only."""
import time
from agent.domain_filter import DomainTable, suffixes, hostname


class BrowserTiming:
    def __init__(self, cache, *, monotonic=time.monotonic):
        self.cache, self.monotonic = cache, monotonic
        self.table = DomainTable()
        self.domain, self.deadline = None, 0
        self.executable = None

    def observe(self, value, executable=None):
        self.domain = hostname(value) if value and self.table.registrable(value) else None
        self.deadline = self.monotonic() + 3
        self.executable = executable

    def active(self, executable):
        if (executable and executable.lower() in {'chrome.exe', 'msedge.exe'} and
                (self.executable is None or self.executable == executable.lower()) and
                self.monotonic() < self.deadline):
            return self.domain
        return None

    def category(self, policy, domain):
        rules = {r.domain: r for r in policy.domain_rules}
        rule = next((rules[s] for s in suffixes(domain) if s in rules), None)
        return rule.category if rule else self.table.category(domain)

    def add(self, policy, day, domain, seconds):
        value = self.cache.get('domain_usage', {})
        if value.get('day') != day:
            value = {'day': day, 'domains': {}, 'categories': {}}
        rules = {r.domain: r for r in policy.domain_rules}
        category = self.category(policy, domain)
        # Most-specific domain rules use suffix totals; category totals count once.
        for name in {self.table.registrable(domain), *(name for name in suffixes(domain) if name in rules)}:
            value['domains'][name] = value['domains'].get(name, 0) + seconds
        value['categories'][category.value] = value['categories'].get(category.value, 0) + seconds
        self.cache.put('domain_usage', value)

    def used(self, day, category, domain):
        value = self.cache.get('domain_usage', {})
        if value.get('day') != day:
            return 0
        return value['domains'].get(domain, 0) if domain else value['categories'].get(category.value, 0)
