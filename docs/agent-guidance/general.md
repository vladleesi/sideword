# General engineering

## Task guidance

- Record user decisions and rejected directions with reasons in the project's
  existing decision record. Create none unasked.
- Minimize security and performance risks. Resolve conflicts against project
  requirements and explain the trade-off.
- Justify new dependencies, services and abstractions with unmet constraints.
- Keep absent, empty, invalid and failed results distinct where callers rely
  on them. Define cleanup ownership, overlap and cancellation behavior.
- Measure optimizations on the affected workload. Specify cache keys, lifetime
  and invalidation.
- On revert, remove code used only by that change and verify restored behavior.
- Name parameters, properties, locals and test helpers by value, collections by
  element and similar values by role. Keep domain terms distinct. Review new
  and changed names before handoff.
- Name files for their type or shared purpose. Keep feature-independent helpers
  in generically named files at the lowest level using them, outside feature files.
- Explain intent and surprises in comments and API docs. Describe mechanics
  only where the code cannot show them.
- Match project prose to audience and voice. Place prerequisites near use.
  Run examples, edit generated specs at their source and check affected links
  and anchors.
