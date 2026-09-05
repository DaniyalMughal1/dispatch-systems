"""C. Public benchmark adaptations.

Established DARP instances translated into V1 SchedulingRequests by test-only adapters. The
production CSV importer is never involved. Instance files are downloaded on demand by
`python -m sample_data.corpus.benchmarks.download` (checksum-pinned, never committed) and the
tests skip when they are absent.
"""
