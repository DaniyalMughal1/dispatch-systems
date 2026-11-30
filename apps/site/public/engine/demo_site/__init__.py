"""Public-demo adapter for dispatchs.ca (docs/specs/public-demo.md).

Everything the public website shows is produced here by calling the real engine:
`dispatch_api.services.simulate_schedule` (input validation -> CP-SAT optimizer -> independent
validator -> explanations), `dispatch_api.overrides.apply_manual_overrides` for what-if edits and
`dispatch_api.services.compare_proposals` for comparisons. This package never imports
`dispatch_api.optimizer` for decisions, never re-implements a hard constraint, never writes to the
product database and never touches production routing snapshots or the Google Routes provider.

Travel times come from a self-hosted OSRM router over an OpenStreetMap extract, recorded once into
a matrix file (`demo_site/data/`) and replayed by `MatrixTravelTimeProvider`. All riders, trips,
appointments and fleet records are synthetic.

Keep this `__init__` free of imports: `demo_site.challenge` and `demo_site.travel` also run inside
Pyodide in the browser, where OR-Tools is not available.
"""
