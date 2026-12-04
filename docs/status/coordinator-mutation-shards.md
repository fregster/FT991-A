# Coordinator: mutation gate in shards

- The mutation gate runs as eight parallel CI jobs, one per shard of modules, plus the
  required "mutation testing (score gate)" job that scores them together. The threshold
  and the "not checked fails" rule are unchanged.
- Shards are dealt by the code inside each module's functions. On batch 3's mutant set
  (10,258 mutants) the largest shard holds 1,593, against 10,258 for the single job.
- The score job always runs and fails if any shard failed or was cancelled: a skipped
  required check would otherwise count as passing.
- The uv cache stays off, as in every other job.
