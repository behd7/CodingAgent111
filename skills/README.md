# Project Skills

Place project-level Skills in this directory. Each Skill must use its own
directory and contain a `SKILL.md` file with YAML frontmatter.

Example:

```text
skills/
└── python-testing/
    └── SKILL.md
```

```markdown
---
name: python-testing
description: Run and diagnose Python tests when a task involves pytest.
---

# Python Testing

Instructions for the Agent...
```

`create_deep_agent` discovers the Skill metadata at startup. The Agent reads
the complete `SKILL.md` only when its description matches the current task.
