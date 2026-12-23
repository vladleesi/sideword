# Git operations

## Task guidance

- Write concise, descriptive subjects in project style. Check instructions,
  tooling or history if unclear.
- For large changes reviewed per commit or PR, propose splits by dependency,
  never by size alone. Explain impractical splits. Each commit must build and
  pass its required checks.
- Commit regenerated artifacts separately and name the generator unless needed
  for the hand-written commit to build or pass checks. Keep lockfiles with
  corresponding manifest changes.
- Before rebuilding commits from snapshots or partial staging, replay them in
  a disposable clone. Compare the final tree with the intended tree, including
  deletions, modes and symlinks.
- Under Conventional Commits, classify the whole diff, split independent types
  where practical and mark and describe breaking changes.
- Make commits and PRs self-contained. State limitations directly. Link only
  accessible material, never ignored, local or private notes. Reserve risks
  headings for risks and rollout steps.
