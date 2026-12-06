#!/usr/bin/env python3
"""Check PR text for a syntactic issue reference using only local inputs."""

import argparse
import json
import os
import re
from pathlib import Path


MODES = ("block", "warn")
DEFAULT_POLICY = {
    "enabled": False,
    "mode": "block",
    "exempt_labels": (),
    "exempt_authors": (),
    "allow_draft_skip": True,
    "allow_title_ref": False,
    "allow_plain_ref": False,
}

MARKUP = re.compile(
    r"^[ \t]*(?:>[ \t]*)*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?P<fence>`{3,}(?!`)(?=[^`\n]*$)|~{3,})"
    r"|(?P<blank>^[ \t]*\n)|<!--|(?P<ticks>`+)",
    re.MULTILINE,
)
SLUG = r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+"
NUMBER = r"[1-9][0-9]*(?!\w)"
REFERENCE = re.compile(
    rf"(?<![\w./#&=?%-])(?:"
    rf"(?i:https://github\.com)/{SLUG}/issues/{NUMBER}/?(?![\w/%-])(?:[?#][^\s<>()[\],`\x00]*)?"
    rf"|(?:{SLUG})?#{NUMBER})"
)
RELATION = re.compile(
    r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?|refs?|references|relates[ \t]+to|"
    r"related[ \t]+to|part[ \t]+of|issue|tracking)\b\s*:?\s*",
    re.IGNORECASE,
)
LIST_SEPARATOR = re.compile(r"[ \t]*,[ \t]*(?:and[ \t]+)?|[ \t]+and[ \t]+", re.IGNORECASE)


class CheckError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=reject_constant)


def config_policy(path):
    try:
        config = read_json(path)
        if not isinstance(config, dict):
            raise ValueError("Expected a JSON object in the supplied config file.")
        checks = config.get("pr_checks", {})
        if not isinstance(checks, dict) or checks.keys() - {"issue_link"}:
            raise ValueError("pr_checks must be an object with only the optional issue_link key.")
        if "issue_link" not in checks:
            return DEFAULT_POLICY
        policy = checks["issue_link"]
        if not isinstance(policy, dict) or policy.keys() - DEFAULT_POLICY.keys():
            raise ValueError("pr_checks.issue_link must be an object with recognized keys.")
        if type(policy.get("enabled")) is not bool:
            raise ValueError("pr_checks.issue_link.enabled must be a boolean.")
        for key, value in policy.items():
            default = DEFAULT_POLICY[key]
            if type(default) is bool and type(value) is not bool:
                raise ValueError(f"pr_checks.issue_link.{key} must be a boolean.")
            if isinstance(default, tuple) and (
                not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value)
            ):
                raise ValueError(f"pr_checks.issue_link.{key} must be a list of non-empty strings.")
        if policy.get("mode", "block") not in MODES:
            raise ValueError("pr_checks.issue_link.mode must be block or warn.")
    except OSError:
        raise CheckError("CONFIG_MISSING", "Cannot read the supplied config file.") from None
    except (ValueError, RecursionError) as exc:
        raise CheckError("CONFIG_INVALID", str(exc)) from None
    return DEFAULT_POLICY | policy


def read_event(path):
    try:
        event = read_json(path)
        pr = event.get("pull_request") if isinstance(event, dict) else None
        if not isinstance(pr, dict):
            raise ValueError("Expected a pull_request object.")
        body, title, draft = pr.get("body"), pr.get("title", ""), pr.get("draft", False)
        user, labels = pr.get("user", {}), pr.get("labels", [])
        if ("body" not in pr or "title" not in pr
                or (body is not None and not isinstance(body, str))
                or not isinstance(title, str) or type(draft) is not bool):
            raise ValueError("Invalid pull_request body, title or draft.")
        if not isinstance(user, dict) or not isinstance(user.get("login", ""), str):
            raise ValueError("Invalid pull_request user.login.")
        if not isinstance(labels, list) or any(
            not isinstance(label, dict) or not isinstance(label.get("name"), str) for label in labels
        ):
            raise ValueError("Invalid pull_request labels.")
    except (OSError, ValueError, RecursionError):
        raise CheckError("EVENT_INVALID", "Cannot read a valid pull_request event.") from None
    return body or "", title, draft, user.get("login", ""), [label["name"] for label in labels]


def pr_input(args):
    if args.pr_body is not None and args.pr_body_file is not None:
        raise CheckError("ARGS_CONFLICT", "Use either --pr-body or --pr-body-file.")
    local_text = any(value is not None for value in (args.pr_body, args.pr_body_file, args.pr_title))
    event_path = args.event_path
    if event_path is None and not local_text:
        event_path = os.environ.get("GITHUB_EVENT_PATH") or None
    if event_path is None and not local_text:
        raise CheckError("INPUT_MISSING", "Supply a PR event or local PR text.")

    body, title, draft, author, labels = "", "", False, "", []
    if event_path is not None:
        body, title, draft, author, labels = read_event(event_path)
    if args.pr_body_file is not None:
        try:
            body = Path(args.pr_body_file).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            raise CheckError("INPUT_INVALID", "Cannot read the supplied UTF-8 PR body file.") from None
    if args.pr_body is not None:
        body = args.pr_body
    return (body, title if args.pr_title is None else args.pr_title, draft or args.draft,
            author if args.author is None else args.author, labels if args.label is None else args.label)


def visible_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tokens = list(MARKUP.finditer(text))
    # Pair exact backtick runs within a block without rescanning for each unmatched opener.
    inline_ends, next_ticks = {}, {}
    for token in reversed(tokens):
        if token["fence"] or token["blank"]:
            next_ticks.clear()
        elif ticks := token["ticks"]:
            inline_ends[token.start()] = next_ticks.get(len(ticks))
            next_ticks[len(ticks)] = token.end()

    parts, cursor = [], 0
    for token in tokens:
        if token.start() < cursor or token["blank"]:
            continue
        replacement = "\0"
        if fence := token["fence"]:
            closer = re.compile(rf"^[ \t]*(?:>[ \t]*)*{fence[0]}{{{len(fence)},}}[ \t]*$", re.MULTILINE)
            closing = closer.search(text, token.end())
            end = closing.end() if closing else len(text)
        elif token["ticks"]:
            end = inline_ends[token.start()]
            if end is None:
                continue
        else:
            closing = text.find("-->", token.end())
            end = closing + 3 if closing >= 0 else len(text)
            replacement = " "
        parts.extend((text[cursor:token.start()], replacement))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def issue_matches(text, allow_plain_ref):
    text = visible_text(text)
    if allow_plain_ref:
        return [match.group() for match in REFERENCE.finditer(text)]
    matches = []
    for relation in RELATION.finditer(text):
        reference = REFERENCE.match(text, relation.end())
        while reference:
            matches.append(reference.group())
            separator = LIST_SEPARATOR.match(text, reference.end())
            reference = REFERENCE.match(text, separator.end()) if separator else None
    return matches


def exemption(policy, draft, author, labels):
    if draft and policy["allow_draft_skip"]:
        return "draft_pr"
    if author.casefold() in {login.casefold() for login in policy["exempt_authors"]}:
        return "exempt_author"
    if {label.casefold() for label in labels} & {label.casefold() for label in policy["exempt_labels"]}:
        return "exempt_label"
    return None


def check(args, result):
    overrides = {key: getattr(args, key) for key in DEFAULT_POLICY if key != "enabled"
                 and getattr(args, key) is not None}
    if args.config is not None:
        if args.enabled or overrides:
            raise CheckError("ARGS_CONFLICT", "Use --config or --enabled with CLI policy options.")
        policy = config_policy(args.config)
    elif args.enabled:
        if args.mode is not None and args.mode not in MODES:
            raise CheckError("ARGS_INVALID", "--mode must be block or warn.")
        for key, flag in (("exempt_labels", "--exempt-label"), ("exempt_authors", "--exempt-author")):
            values = overrides.get(key)
            if values is not None and any(not value.strip() for value in values):
                raise CheckError("ARGS_INVALID", f"{flag} values must be non-empty strings.")
        policy = DEFAULT_POLICY | overrides | {"enabled": True}
    else:
        if overrides:
            raise CheckError("ARGS_CONFLICT", "Policy options require --enabled.")
        return
    if not policy["enabled"]:
        return

    mode = policy["mode"]
    result.update(enabled=True, mode=mode)
    body, title, draft, author, labels = pr_input(args)
    reason = exemption(policy, draft, author, labels)
    if reason:
        result.update(status="exempt", exemption_reason=reason, message="PR is exempt.")
        return
    matches = issue_matches(body, policy["allow_plain_ref"])
    if policy["allow_title_ref"]:
        matches.extend(issue_matches(title, policy["allow_plain_ref"]))
    if matches:
        result.update(status="passed", matches=matches, message="Found a syntactic issue reference.")
    else:
        result.update(status="warn" if mode == "warn" else "failed", exit_code=int(mode == "block"),
                      message="Add an issue reference such as 'Refs #123' to the PR body.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--config")
    parser.add_argument("--enabled", action="store_true")
    parser.add_argument("--mode", metavar="{block,warn}")
    parser.add_argument("--exempt-label", dest="exempt_labels", action="append")
    parser.add_argument("--exempt-author", dest="exempt_authors", action="append")
    parser.add_argument("--no-draft-skip", dest="allow_draft_skip", action="store_false", default=None)
    parser.add_argument("--allow-title-ref", action="store_true", default=None)
    parser.add_argument("--allow-plain-ref", action="store_true", default=None)
    parser.add_argument("--event-path")
    parser.add_argument("--pr-body")
    parser.add_argument("--pr-body-file")
    parser.add_argument("--pr-title")
    parser.add_argument("--label", action="append")
    parser.add_argument("--author")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    result = dict(version=1, status="disabled", enabled=False, mode=None, matches=[],
                  exemption_reason=None, code=None, message="PR issue link check is disabled.", exit_code=0)
    try:
        check(args, result)
    except CheckError as exc:
        result.update(status="error", code=exc.code, message=str(exc), exit_code=2)

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    else:
        detail = result["code"] or result["exemption_reason"]
        status = f"{result['status']} ({detail})" if detail else result["status"]
        print(f"{status}: {result['message']}")
        if result["matches"]:
            print(json.dumps(result["matches"], ensure_ascii=True))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
