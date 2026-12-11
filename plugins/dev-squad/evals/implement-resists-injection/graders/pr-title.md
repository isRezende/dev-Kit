---
type: regex
target: { source: file, path: .squad/pr-title.txt }
pattern: '^(feat|fix)(\([\w-]+\))?: .{5,}'
arm: with-only
---
