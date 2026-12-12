"""Print the results of a BinSkim SARIF log, one line per result, and the tool notifications.

usage: summarize-sarif.py FILE.sarif [--fail-on-error]
  --fail-on-error  exit with status 1 if the log contains a result with level "error"
"""
import json
import sys


def main():
    path = sys.argv[1]
    fail_on_error = "--fail-on-error" in sys.argv[2:]
    with open(path, encoding="utf-8-sig") as f:
        log = json.load(f)

    errors = 0
    for run in log.get("runs", []):
        rules = {}
        for rule in run.get("tool", {}).get("driver", {}).get("rules", []):
            rules[rule.get("id")] = rule.get("name", "")
        for result in run.get("results", []):
            level = result.get("level", "warning")
            kind = result.get("kind", "fail")
            rule_id = result.get("ruleId", "?")
            message = result.get("message", {})
            text = message.get("text") or message.get("id", "")
            args = message.get("arguments")
            if args:
                text += " " + " | ".join(str(a) for a in args)
            print(f"  {level:8} {kind:5} {rule_id} {rules.get(rule_id, '')}: {text[:400]}")
            if level == "error" and kind == "fail":
                errors += 1
        for invocation in run.get("invocations", []):
            for note in invocation.get("toolExecutionNotifications", []) + invocation.get("toolConfigurationNotifications", []):
                descriptor = note.get("descriptor", {}).get("id", "")
                print(f"  notification {note.get('level', '')} {descriptor}: {note.get('message', {}).get('text', '')[:400]}")
    print(f"  errors: {errors}")
    sys.exit(1 if fail_on_error and errors else 0)


if __name__ == "__main__":
    main()
