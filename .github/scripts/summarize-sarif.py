"""Print the failed BinSkim results of a SARIF log, and fail on errors that are not allowed.

usage: summarize-sarif.py FILE.sarif [--allow RULE ...] [--fail-on-error]
  --allow RULE     an error of this rule (for example BA2012) is reported but does not fail.
                   The workflow lists the reason for each allowed rule next to the option.
  --fail-on-error  exit with status 1 if the log contains an error result that is not allowed,
                   or if BinSkim reported an error notification (for example, a missing PDB)
"""
import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sarif")
    parser.add_argument("--allow", action="append", default=[])
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args()

    with open(args.sarif, encoding="utf-8-sig") as f:
        log = json.load(f)

    errors = 0
    passed = []
    for run in log.get("runs", []):
        rules = {rule.get("id"): rule.get("name", "") for rule in run.get("tool", {}).get("driver", {}).get("rules", [])}
        for result in run.get("results", []):
            level = result.get("level", "warning")
            kind = result.get("kind", "fail")
            rule_id = result.get("ruleId", "?")
            if kind == "pass":
                passed.append(rule_id)
                continue
            if kind != "fail":
                continue
            message = result.get("message", {})
            text = message.get("id", "")
            arguments = message.get("arguments") or []
            if arguments:
                text += ": " + " | ".join(str(a) for a in arguments[1:])
            allowed = level == "error" and rule_id in args.allow
            label = "error (allowed)" if allowed else level
            print(f"  {label:15} {rule_id} {rules.get(rule_id, '')}: {text[:300]}")
            if level == "error" and not allowed:
                errors += 1
        for invocation in run.get("invocations", []):
            notes = invocation.get("toolExecutionNotifications", []) + invocation.get("toolConfigurationNotifications", [])
            for note in notes:
                if note.get("level") == "error":
                    errors += 1
                    print(f"  notification error: {note.get('message', {}).get('text', '')[:300]}")
    print(f"  passed: {' '.join(sorted(set(passed)))}")
    print(f"  errors that fail the check: {errors}")
    sys.exit(1 if args.fail_on_error and errors else 0)


if __name__ == "__main__":
    main()
