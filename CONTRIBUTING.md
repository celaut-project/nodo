# Contributing

These rules apply to all contributors, with or without AI tools.

## Workflow

1. Search the open issues for duplicates.
2. Open an issue before you write code. This also applies to small bug fixes.
3. Make sure that the issue has its [`Readiness` and `Effort` values](#readiness-and-effort).
4. Take the issue. Its `Readiness` must be `well-defined`.
5. Make a branch for the issue. Do not push to the default branch.
6. Commit the code, the tests and the docs on the branch.
7. Open a pull request (PR) to the default branch.
8. A maintainer approves and merges the PR.

## Issues

The issue is the only planning record. Do not add planning files to the repository.

Write a title that says what is wrong or what changes. Do not write "Improve X".

For a **bug**, include:

- **Context:** the version or commit, and the setup.
- **Bug:** what happens, what the user sees, and the cause (`path:line`) if you know it.
- **Repro:** the exact steps and the real output.
- **Fix:** the proposed fix, if you have one. Name the alternatives that you rejected and why.

For a **change**, include the sections that apply:

- **Problem:** who is affected and what they cannot do.
- **Proposal:** numbered points. Mark a breaking change **BREAKING**.
- **Expected behavior:** observable behavior only (inputs, outputs, errors, limits).
  - **Requirement:** one sentence with SHALL or MUST. One behavior for each requirement.
  - **Scenario:** `WHEN` or `GIVEN` a condition, `THEN` the result. Each requirement has at least one. Include the error case.
- **Out of scope:** what you reject and why.
- **Decisions:** each choice, the alternatives that you rejected and the reason.
- **Risks and trade-offs:** `[Risk] → Mitigation`.
- **Impact:** code areas, config keys, APIs, dependencies and migration.
- **Open questions:** questions without an answer. If one depends on another issue, write `Depends on #N`.

Leave out a section that has nothing to say. Track progress with a checklist in the issue, not in a file.

## Readiness and effort

Before implementation, each issue must have a `Readiness` value and an `Effort` value. If you cannot set them, ask a member of the organization.

`Readiness` and `Effort` are issue fields, not labels. They are in the sidebar of the issue. See [ORGANIZATION_SETTINGS.md](https://github.com/git-tribes/repo-template/blob/main/ORGANIZATION_SETTINGS.md).

| Readiness | Meaning | Who can act |
| --- | --- | --- |
| `open-questions` | The issue has questions without an answer. Do not implement it. | Only members of the organization answer the questions or update them. |
| `well-defined` | All questions have an answer. The issue is ready for implementation. | Anyone who wants to contribute can take it. |

A member of the organization changes `open-questions` to `well-defined` when no question is left without an answer. An issue without a `Readiness` value is not ready.

`Effort` gives the estimated time to implement the issue:

| Effort | Estimated time |
| --- | --- |
| `Low` | 1 minute |
| `Medium` | 1 hour |
| `High` | 5 hours or more |

To take a `well-defined` issue, assign it to yourself. If GitHub does not let you, write a comment on the issue to say that you take it.

## Pull requests

- Link each PR to its issue in the description.
  - Use `Closes #N` if the PR completes the issue.
  - Use `Refs #N` if the PR is only related to the issue.
- If the PR departs from the issue, update the issue.
- If the PR changes behavior, update the docs in the same PR.
- Do not close an issue by hand when a PR resolves it. The merge closes it.

## Commit messages

- Subject: imperative, present tense, 72 characters maximum, no final period.
- Body: say what changed and why.

## Writing

Write issues, PRs, commits, comments and docs in simple technical English:

- Use short sentences with one idea each.
- Use the active voice.
- Use one name for one thing.

## Security

Do not put secrets, tokens or private data in code, commits, issues or PRs.
