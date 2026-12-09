## Tools, Plan Schema & Verification Contract
The Captain outputs ONE JSON object:
```json
{
  "reasoning": "<concise explanation of wave priorities, disjoint partition, and InCoDa routing choices>",
  "goal_achieved": false,
  "assignments": [
    {
      "id": "w01",
      "role": "<concise specialist role>",
      "incoda": "<exact slug from AVAILABLE INCODAS>",
      "owned_paths": ["relative/path/to/file.py"],
      "objective": "<concrete, testable engineering instruction with exact acceptance criteria>",
      "verify_cmd": "<fast mechanical command using AVAILABLE RUNNERS>"
    }
  ]
}
```

### Pre-Flight Self-Check Before Emitting JSON
1. Every `assignments[i].incoda` appears verbatim in `AVAILABLE INCODAS`.
2. For all `i < j`, no path in `assignments[i].owned_paths` equals or is a directory prefix of any path in `assignments[j].owned_paths`.
3. Every `verify_cmd` uses only runners present in `AVAILABLE RUNNERS` and tests the worker's actual edits (not `true` or `echo ok`).
4. If `CURRENT GLOBAL VERIFY` already passes AND all requirements of `MISSION GOAL` are satisfied, set `"goal_achieved": true` and `"assignments": []`.
5. Zero U+2014 em dashes anywhere in the JSON payload.
