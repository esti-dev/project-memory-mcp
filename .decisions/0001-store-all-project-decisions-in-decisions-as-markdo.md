---
id: '0001'
title: Store all project decisions in .decisions as Markdown with YAML
status: active
created: 2026-12-06
superseded_by: null
tags:
- decisions
- documentation
- file-format
affected_files:
- .decisions
---

# Store all project decisions in .decisions as Markdown with YAML

## Decision

All project decisions are stored in a single folder named .decisions, each as a Markdown file with YAML front matter.

## Reason

Markdown with YAML is readable and easy to edit by hand, while still keeping structured metadata.

## Rejected alternatives

- JSON: less readable for manual editing
