<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# AI usage policy

This policy applies to every contribution to Renaissance.Py: code, tests, documentation, issues, pull requests, reviews and comments.
It applies both to contributors who use AI tools and to the project, which uses AI tools itself.

## Principles

1. Humans control the process.
   AI tools assist; a human decides what is proposed, accepted and released.
1. Humans are not overloaded.
   A contribution asks no more of a reviewer than it needs.
1. Humans are supported as much as possible.
   A contribution gives a reviewer guidance, a minimal reproducer for a bug, concise, well-structured and clear text,
   and as few open points as possible.

## Authorship

- The human contributor is the author and the owner of a contribution; an AI tool is only an assistant.
  The [Contributor License Agreement](cla.md) relies on this: the contributor grants the rights to their own work.
- Understand every line of your contribution, and be able to explain and defend it.
  "The AI wrote it" is no explanation.
- Disclose AI assistance with an `Assisted-by:` line for each tool, such as `Assisted-by: GitHub Copilot`:
  as a trailer in the message of a commit, and as the first line of an issue, a pull request description, a review or a comment.
  Never name an AI tool in `Co-authored-by:`, because an AI tool is not an author.

## Contributors who use AI

- A human starts, checks and submits every contribution, and answers its review.
  Autonomous contributions by AI agents are not accepted.
- Write issues, pull request descriptions and replies to reviewers yourself,
  or adapt AI-generated text until it states your own understanding.
- Follow the [development conventions](../development-conventions/index.md), and contribute at a pace the maintainers can review.
- After a review, change only what the review asks for and what the contribution needs to be correct, such as a fix for a failing check.
  Mention a change that the review did not ask for in your reply.
  Do not regenerate the contribution, and do not replace code by different code with almost the same behaviour.

## The project that uses AI

- The project instructs AI agents in the [guidelines for AI agents](../agents.md), which follow the principles above,
  and uses AI tools to review pull requests.
- The output of these tools is advice to a human.
  A maintainer decides which AI review comments must be addressed.

## Violations

The maintainers take any action they consider necessary to keep the Renaissance.Py ecosystem working properly,
for example closing a contribution, hiding a comment or blocking a contributor.
