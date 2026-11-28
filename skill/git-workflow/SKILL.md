---
name: git-workflow
description: House rules for committing and branching with git in this repository. Use it when the user asks to commit, create a branch, write a commit message or tidy up history.
---

# Git workflow

Follow these steps every time you work with git in this repository.

## Before anything else

1. Run `git status` first. Read it before you change anything.
2. If there are files you did not change, leave them alone and tell the user.
3. Never run `git push --force`, `git reset --hard` or `git clean -fd` unless the user asks for that exact command.

## Branches

- Never commit straight to `main`.
- Name new branches `<type>/<short-topic>`, for example `fix/login-timeout` or `docs/readme-install`.
- Allowed types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`.
- Use lowercase letters, digits and hyphens only in the topic.
- Create the branch with `git switch -c <name>`.

## Commit messages

- First line: `<type>: <what changed>`, at most 72 characters, imperative mood ("add", not "added").
- Leave one blank line after the first line.
- Body: explain why the change was needed, not how. Wrap lines at 72 characters.
- One logical change per commit. If the diff mixes two changes, split it with `git add -p`.
- Never put secrets, tokens or passwords in a commit message or a committed file.

## Before you commit

1. Run `git diff --staged` and read the whole diff.
2. Check that no file larger than 5 MB is staged.
3. Check that no `.env` file or key file is staged.
4. If the repository has tests, run them and say whether they passed.

## Looking at history

- Use `git log --oneline -n 10` for a quick view.
- Use `git log -p -- <file>` to see how one file changed.
- Use `git show <commit>` to explain one commit to the user.

## When something goes wrong

- If a merge has conflicts, stop and show the user the conflicting files. Do not pick a side yourself.
- If you are unsure, ask the user before running a command that changes history.
