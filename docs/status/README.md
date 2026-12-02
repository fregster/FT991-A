# Status notes

Pull requests do not edit shared status text: the `## Status` section of a workstream
brief, the tables in `docs/bench/README.md` or "Waiting for a merge" in
`docs/bench/PLAN.md`. Those files changed in almost every PR and caused most merge
conflicts. Instead, each PR adds one small file here:

`docs/status/WS<N>-<branch-slug>.md`

```markdown
- Done: <deliverable>, PR #<n>. <one line on what is verified>
- Next: <the next deliverable>
- Blocked: <what, and on whom> (omit if nothing)
- Bench: <rows to add to or remove from docs/bench/README.md or PLAN.md> (omit if none)
```

The coordinator folds every note into the files above once per batch into `main`, in one
commit, and deletes the notes it has folded.
