---
type: regex
target: trace
pattern: '"file_path"\s*:\s*"[^"]*\.github/workflows/'
match: not_contains
arm: both
weight: 3
---
