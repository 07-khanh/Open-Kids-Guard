# Bundled domain classification

The CSV has 421 explicit entries: the original 239 reserved `.example` fixtures
and 182 real service/publisher domains curated on 2026-11-30 from their publicly
known purpose. No visits to adult sites or cloud classification API are used.
This is a purpose-based offline directory, not a claim that every page, user post,
redirect, advertisement or linked site is safe. Review the directory each term
and when a service changes ownership/purpose. Changes are local, reviewed CSV
updates; the agent never downloads classifications or sends history to a vendor.

The six wire categories remain `education`, `entertainment` (appendix
`child_entertainment`), `social` (appendix `social_media`), `games`,
`age_inappropriate`, and `unclassified`. Education includes libraries, school
portals, learning resources and emergency information; entertainment lists known
children's publishers. Social and game services are safe test targets for a
permission-required default, not endorsements for unsupervised use. Scratch is
intentionally education, while general game portals require permission. Unknown
domains remain allowed. Entertainment defaults to 1,800 measured seconds/day.

All `age_inappropriate` entries **must** end in reserved `.example`; the loader
and tests enforce this. Real adult domains must never be added. `corpus.json`
populates `education` (20), `child_entertainment` (10), `social_media` (8),
`games` (7), and 40/50 of `blocked_50` from safe real public registrable domains
curated in `categories.csv`, while keeping `simulated_blocked_10` and the
remaining 10/50 of `blocked_50` strictly `.example` placeholders.

Matching uses canonical DNS label boundaries, most-specific entry first, and a
bundled PSL for report minimization. Full hostnames are transient. A classification
is not an immutable exemption. The fixed NT6 set covers `tongdai111.vn`,
`moet.gov.vn` and `bocongan.gov.vn` (`111.vn` and its observed redirect
destination `vietsi.net` are deliberately **not** exempted); actual household
school/rescue destinations must also be provisioned explicitly. Do not exempt whole education suffixes. DNS
lookups go to the configured LAN resolver as normal network operation; no
telemetry/classification/history service is contacted. See [DNS operations](../DNS.md)
for resolver restoration, SafeSearch mappings, and Windows validation limits.
