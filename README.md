# Agent approval template

A template for deciding what an AI agent may do on its own, what needs a person's approval, and what it must not do.

It is written for small teams that hand routine work to agents: updating a website, handling mail and appointments, or maintaining a code repository. You fill in one file, and people and agents refer to the same rules.

[日本語](README.ja.md)

## What is in it

| File | Use |
| --- | --- |
| [`policy.toml`](policy.toml) | The rules. Copy this file and replace the entries |
| [`examples/`](examples/) | Filled-in policies for a website, an office assistant, and a code repository |
| [`templates/agent-instructions.md`](templates/agent-instructions.md) | Text to paste into `AGENTS.md`, `CLAUDE.md`, or a system prompt |
| [`templates/approval-request.md`](templates/approval-request.md) | What an agent should show when it asks for approval |
| [`templates/approval-log.csv`](templates/approval-log.csv) | A record of approvals and whether each one changed the outcome |
| [`check_policy.py`](check_policy.py) | Finds missing entries and misspelled keys, and looks up the decision for an action |

## The four decisions

| Decision | The agent | You must write down |
| --- | --- | --- |
| `auto` | does it and reports afterwards | how to undo it |
| `auto_after_check` | does it once an automatic check has passed | the check, and how to undo it |
| `ask` | prepares it and waits | what the approver needs to see |
| `never` | does not do it | what it should do instead |

An action that is not on the list gets the `default`, which is `ask` in the template. It can also be `never`.

A check counts only if the agent cannot weaken it on its own. If the agent can edit the tests or the script that does the comparison, put any change that removes, skips, or loosens them under `ask` or `never`.

## How to choose

Take each action and answer these in order. Stop at the first yes.

1. Is it something the agent should not do even with approval? Changing these rules, widening its own access, and exposing credentials or personal details belong here. Use `never`.
2. Is it impossible or expensive to undo? Use `ask`.
3. Will someone outside the team see it, or does it spend money? Use `ask`. The one exception is content of the same kind that you publish regularly from a source you trust. Once the approver has cleared that pattern in advance, `auto_after_check` can be enough. The exception does not cover spending.
4. Could a program tell whether the result is correct? Use `auto_after_check`.
5. Otherwise, if it stays inside the team and can be undone, use `auto`.

For a sports club, that could mean `ask` for a reply to a member, because a sent email cannot be taken back, and `auto_after_check` for a match result copied from the official score sheet.

## Start

1. Create your own copy of this repository with **Use this template**, or clone it. If a file in `examples/` is close to your work, copy it over `policy.toml`. Then enter the approver in `policy.toml` and list about ten actions your agent performs most often.
2. Under `[approval]`, set how long an approval lasts and what never counts as one. Under `[[stop]]`, write the situations in which the agent must stop, whatever the decision says.
3. Check that nothing is missing. This needs Python 3.11 or later and no other packages.

   ```sh
   python3 check_policy.py validate policy.toml
   ```

4. Paste `templates/agent-instructions.md` into the instructions your agent reads.
5. Record each request in `templates/approval-log.csv`, including the ones you refuse. `version` identifies what was shown, `result` is `approved`, `changed`, or `refused`, and `outcome_changed` is `yes` unless you approved it as it was.
6. After a month, see which approvals changed anything.

   ```sh
   python3 check_policy.py review templates/approval-log.csv
   ```

To look up one action from a script, use `decide`. Its exit code is 10 for `auto`, 11 for `auto_after_check`, 12 for `ask`, and 13 for `never`. Any other code means there is no decision, so do not go ahead.

```sh
python3 check_policy.py decide policy.toml send_message
```

## Why keep a log

An approval costs the approver time. If the same kind of approval has never changed an outcome, a check may do the job better. The log shows this for each action, and `review` points out any action with at least five requests and no change.

Five requests are enough to raise the question, not to answer it. An approval that changes one request in five still shows five unchanged requests in a row about a third of the time.

Review those approvals before you drop them. Keep the ones where a single mistake would be hard to undo.

## Limits

- This is a set of rules, not an enforcement tool. An agent can misread or ignore instructions. For anything that matters, also remove the access: keep credentials in a separate service, use accounts with narrow permissions, and protect your main branch.
- `check_policy.py` finds gaps in the file. It cannot tell whether your decisions are right. It has been tested on Linux only.
- The rules are based on how I run agents for a nonprofit website, my own office work, and the code behind both. This general version is new and has not been tested by other teams.

If you need the rules enforced on every tool call, use a policy engine that runs before the call. This template can help you decide what to put in it.

## Related work

The ideas are not new. Sorting actions into four levels is described in [AI Agent Approval Policy](https://iamstackwell.com/posts/ai-agent-approval-policy/), and measuring how often an approval changes the outcome in [When Should an AI Agent Ask for Human Approval?](https://dev.to/brennhill/when-should-an-ai-agent-ask-for-human-approval-5a16). This repository turns them into a file to fill in, a log, and a script.

## License

[MIT](LICENSE)
